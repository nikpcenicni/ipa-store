import { describe, expect, it } from 'vitest';
import type { App, Category, Install } from './api';
import { categoryCounts, filterApps, filterInstalled, installedState, isNew, sortApps } from './catalog';

const app = (id: number, name: string, category: Category | null, avg: number | null, count: number, signed: string | null = null): App => ({
  id, bundle_id: `b${id}`, name, developer: id === 1 ? 'Acme' : null, icon_url: null, description: id === 2 ? 'photo editor' : null,
  replaces_app: null, category, rating: { average: avg, count, histogram: { 1: 0, 2: 0, 3: 0, 4: 0, 5: 0 } },
  published_version: { id, app_id: id, version: '1.0', build_version: null, status: 'published', size: null, sha256: null,
    source_id: null, download_url: null, uploaded: false, created_at: '2026-01-01T00:00:00Z', signed_at: signed, error: null, notes: null, released_at: null,
    signed_bundle_id: null },
});
const apps = [app(1, 'Zap', 'games', 4.5, 2, '2026-12-01T00:00:00Z'), app(2, 'Alpha', 'photo-video', null, 0, '2026-12-20T00:00:00Z'),
  app(3, 'Mid', null, 4.5, 9), app(4, 'Beta', 'games', 3, 1)];

describe('apps catalog', () => {
  it('counts categories in display order with uncategorised last', () => {
    expect(categoryCounts(apps)).toEqual([{ cat: 'games', n: 2 }, { cat: 'photo-video', n: 1 }, { cat: null, n: 1 }]);
  });
  it('filters by category and text', () => {
    expect(filterApps(apps, '', 'games').map((a) => a.id)).toEqual([1, 4]);
    expect(filterApps(apps, '', 'none').map((a) => a.id)).toEqual([3]);
    expect(filterApps(apps, 'acme', 'all').map((a) => a.id)).toEqual([1]);
    expect(filterApps(apps, 'PHOTO', 'all').map((a) => a.id)).toEqual([2]);
  });
  it('sorts by name, rating (then count) and recency', () => {
    expect(sortApps(apps, 'name').map((a) => a.name)).toEqual(['Alpha', 'Beta', 'Mid', 'Zap']);
    expect(sortApps(apps, 'rating').map((a) => a.id)).toEqual([3, 1, 4, 2]);
    expect(sortApps(apps, 'updated').map((a) => a.id)[0]).toBe(2);
  });
  it('marks apps signed in the last 14 days as new', () => {
    const now = Date.parse('2026-12-21T00:00:00Z');
    expect(isNew(apps[1], now)).toBe(true);
    expect(isNew(apps[0], now)).toBe(false);
    expect(isNew(apps[2], now)).toBe(false);
  });
});

describe('what this device has', () => {
  const rec = (version_id: number | null, version: string | null, build_version: string | null = null): Install =>
    ({ app_id: 1, version_id, version, build_version, signed_at: null, installed_at: '2026-12-21T00:00:00Z' });
  it('compares the record with the published version', () => {
    expect(installedState(apps[0], undefined)).toBe('no');
    expect(installedState(apps[0], rec(1, '1.0'))).toBe('yes');
    expect(installedState(apps[0], rec(9, '0.9'))).toBe('update');
    expect(installedState(apps[0], rec(null, null))).toBe('update');
    expect(installedState(apps[0], rec(null, '1.0.1'))).toBe('yes'); // newer than the store's
  });
  it('lists updates first, and splits everything in two', () => {
    const list = [1, 2, 3].map((id) => app(id, `App ${id}`, null, null, 0));
    const state = (a: App) => (a.id === 1 ? 'yes' : a.id === 2 ? 'no' : 'update') as 'yes' | 'no' | 'update';
    expect(filterInstalled(list, 'installed', state).map((a) => a.id)).toEqual([3, 1]);
    expect(filterInstalled(list, 'not-installed', state).map((a) => a.id)).toEqual([2]);
    expect(filterInstalled(list, 'all', state)).toHaveLength(3);
  });
});
