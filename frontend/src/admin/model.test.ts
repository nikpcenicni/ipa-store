import { describe, expect, it } from 'vitest';
import type { AdminApp, Source, Version } from '../api';
import {
  appsIn, bundleIdError, compareVersions, facetTest, latestAction, newestFirst, notNewer, parseFacet, sortApps, sourceEntries,
  staleSigned, updateFeed,
} from './model';

const v = (id: number, version: string, status: Version['status'] = 'superseded', extra: Partial<Version> = {}): Version => ({
  id, app_id: 1, version, build_version: null, status, size: null, sha256: 'x', source_id: 1, download_url: null, uploaded: false,
  created_at: '2026-12-01T00:00:00Z', signed_at: null, error: null, notes: null, released_at: null, signed_bundle_id: null, ...extra,
});
const app = (id: number, name: string, versions: Version[], source_ids: (number | null)[] = [1]): AdminApp => ({
  id, bundle_id: `b${id}`, name, developer: null, icon_url: null, description: null, replaces_app: null, category: null, source_category: null, category_override: false, source_ids, versions,
  signing_bundle_id: null, resign_needed: false, installs: { devices: 0, synced: 0 },
});

describe('a final release after its candidates', () => {
  it('is the newest before its build number is known', () => {
    const rc = { ...v(1, '0.5.0', 'published'), build_version: '178' };
    const final = { ...v(2, '0.5.0', 'new'), sha256: null };
    expect(newestFirst([rc, final]).map((x) => x.id)).toEqual([2, 1]);
    expect(latestAction([rc, final]).kind).toBe('sign');
    expect(newestFirst([rc, { ...final, sha256: 'y' }]).map((x) => x.id)).toEqual([1, 2]);
  });
});

describe('version ordering', () => {
  it('sorts by version number, not text', () => {
    const vs = [v(1, '2.9.3'), v(2, '2.10.0'), v(3, '2.8.0'), v(4, '10.0'), v(5, '5.1.10'), v(6, '5.1.9')];
    expect(newestFirst(vs).map((x) => x.version)).toEqual(['10.0', '5.1.10', '5.1.9', '2.10.0', '2.9.3', '2.8.0']);
  });
  it('breaks ties by build then id', () => {
    expect(compareVersions(v(1, '1.0', 'new', { build_version: '10' }), v(2, '1.0', 'new', { build_version: '9' }))).toBeGreaterThan(0);
    expect(compareVersions(v(1, '1.0'), v(2, '1.0'))).toBeLessThan(0);
  });
});

describe('latestAction', () => {
  it('offers only the newest version', () => {
    expect(latestAction([v(1, '2.9.3', 'published'), v(2, '2.10.0', 'new')])).toMatchObject({ kind: 'sign', label: 'Sign 2.10.0' });
    expect(latestAction([v(1, '3.0.2', 'published'), v(2, '3.1.0', 'signed')])).toMatchObject({ kind: 'publish', hint: 'Replaces 3.0.2 for every user.' });
    expect(latestAction([v(1, '1.3.0', 'published'), v(2, '1.2.1', 'new')]).kind).toBe('live');
    expect(latestAction([v(1, '1.0', 'failed')]).kind).toBe('retry');
    expect(latestAction([v(1, '1.0', 'signing')]).kind).toBe('busy');
    expect(latestAction([]).kind).toBe('none');
  });
});

describe('sources as folders', () => {
  const apps = [app(1, 'Beta', [v(1, '1.0')], [1]), app(2, 'Alpha', [v(2, '1.0')], [null]), app(3, 'Gamma', [v(3, '1.0')], [1, 2])];
  const src = (id: number, name: string) => ({ id, name, url: 'u', last_synced_at: null, last_status: null, etag: null, kind: 'altstore' as const, asset_pattern: null, include_prereleases: false, app_id: null, auto_sign: false, auto_publish: false, last_auto_sync_at: null, next_auto_sync_at: null });
  it('lists sources by name and adds uploads when needed', () => {
    expect(sourceEntries([src(2, 'Zed'), src(1, 'Abe')], apps).map((e) => e.key)).toEqual(['1', '2', 'uploads']);
    expect(sourceEntries([src(1, 'Abe')], [apps[0]]).map((e) => e.key)).toEqual(['1']);
  });
  it('filters apps by source key', () => {
    expect(appsIn('1', apps).map((a) => a.id)).toEqual([1, 3]);
    expect(appsIn('uploads', apps).map((a) => a.id)).toEqual([2]);
    expect(appsIn('all', apps)).toHaveLength(3);
  });
  it('sorts apps', () => {
    expect(sortApps(apps, 'name', true).map((a) => a.name)).toEqual(['Alpha', 'Beta', 'Gamma']);
    expect(sortApps(apps, 'default', false).map((a) => a.id)).toEqual([3, 2, 1]);
  });
});

describe('device facets', () => {
  it('parses and tests facets', () => {
    expect(parseFacet('user:3')).toBe('user:3');
    expect(parseFacet('bogus')).toBe('all');
    const d = { user_id: null, status: 'approved' } as never;
    expect(facetTest('unassigned')(d)).toBe(true);
    expect(facetTest('user:1')(d)).toBe(false);
  });
});

describe('linking a GitHub repository', () => {
  const src = (id: number, kind: Source['kind'], app_id: number | null = null): Source => ({
    id, name: `s${id}`, url: '', last_synced_at: null, last_status: null, etag: null, kind,
    asset_pattern: kind === 'github' ? '*.ipa' : null, include_prereleases: false, app_id,
    auto_sign: false, auto_publish: false, last_auto_sync_at: null, next_auto_sync_at: null,
  });
  it('tells where an app gets updates from', () => {
    const manual = app(1, 'M', [v(1, '1.0')], [null]);
    expect(updateFeed(manual, [src(1, 'altstore')]).kind).toBe('none');
    expect(updateFeed(manual, [src(2, 'github', 1)])).toMatchObject({ kind: 'github', source: { id: 2 } });
    expect(updateFeed(app(2, 'A', [v(2, '1.0')], [1]), [src(1, 'altstore')]).kind).toBe('altstore');
    expect(updateFeed({ ...manual, bundle_id: 'github:o/r' }, []).kind).toBe('placeholder');
  });
  it('shows a linked app under its source before the first release', () => {
    const apps = [app(1, 'M', [v(1, '1.0')], [null])];
    expect(appsIn('2', apps, [src(2, 'github', 1)]).map((a) => a.id)).toEqual([1]);
    expect(appsIn('2', apps, [src(2, 'github', null)])).toEqual([]);
  });
  it('warns when the newest release is not newer than the app', () => {
    const vs = [v(1, '1.10.0'), v(2, '1.9')];
    expect(notNewer('1.9.5', vs)?.version).toBe('1.10.0');
    expect(notNewer('1.10.0', vs)?.version).toBe('1.10.0');
    expect(notNewer('1.11', vs)).toBeNull();
    expect(notNewer('1.0', [])).toBeNull();
  });
});

describe('bundle ID override', () => {
  it('validates like the backend', () => {
    expect(bundleIdError('')).toBeNull();
    expect(bundleIdError('  com.example.app ')).toBeNull();
    expect(bundleIdError('my-co.app-2')).toBeNull();
    for (const bad of ['nodots', 'com..x', '.com.x', 'com.x.', 'com.ex ample', 'com.exämple', 'com/x.y', `a.${'b'.repeat(160)}`]) {
      expect(bundleIdError(bad)).not.toBeNull();
    }
  });
  it('lists signed versions that carry another id', () => {
    const a = app(1, 'A', [v(1, '1.0', 'published'), v(2, '1.1', 'signed', { signed_bundle_id: 'com.new' }), v(3, '0.9', 'superseded'), v(4, '1.2', 'new')]);
    expect(staleSigned(a).map((x) => x.id)).toEqual([2]);
    expect(staleSigned({ ...a, signing_bundle_id: 'com.new' }).map((x) => x.id)).toEqual([1]);
    expect(staleSigned({ ...a, versions: [v(1, '1.0', 'published', { signed_bundle_id: 'b1' })] })).toEqual([]);
  });
});
