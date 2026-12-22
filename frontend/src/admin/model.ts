import type { AdminApp, Device, Source, Version } from '../api';

/** Mirrors the backend ordering (docs/api-contract.md › Version ordering); ascending. */
function key(s: string | null | undefined): [number, number, string][] {
  return (s || '').trim().split(/[.\-+_ ]+/).filter(Boolean)
    .map((p) => (/^\d+$/.test(p) ? [1, Number(p), ''] : [0, 0, p.toLowerCase()]));
}
function cmpKey(a: [number, number, string][], b: [number, number, string][]): number {
  for (let i = 0; i < Math.max(a.length, b.length); i++) {
    const x = a[i], y = b[i];
    if (!x) return -1;
    if (!y) return 1;
    if (x[0] !== y[0]) return x[0] - y[0];
    if (x[1] !== y[1]) return x[1] - y[1];
    if (x[2] !== y[2]) return x[2] < y[2] ? -1 : 1;
  }
  return 0;
}
type Ordered = Pick<Version, 'version' | 'build_version' | 'id'> & { sha256?: string | null };
/** A release that wasn't downloaded yet has no build number, and counts as newer than the builds already here. */
const buildKey = (v: Ordered): [number, number, string][] => (!v.build_version && v.sha256 === null ? [[2, 0, '']] : key(v.build_version));
export function compareVersions(a: Ordered, b: Ordered): number {
  return cmpKey(key(a.version), key(b.version)) || cmpKey(buildKey(a), buildKey(b)) || a.id - b.id;
}
export function newestFirst<T extends Ordered>(vs: T[]): T[] {
  return [...vs].sort((a, b) => compareVersions(b, a));
}

export type ActionKind = 'sign' | 'retry' | 'busy' | 'publish' | 'live' | 'none';
export interface LatestAction { kind: ActionKind; version: Version | null; label: string; pill: string; hint: string }

/** What can be done with an app's newest version. Only the newest version is ever offered for signing. */
export function latestAction(versions: Version[], approvedDevices?: number): LatestAction {
  const v = newestFirst(versions)[0] ?? null;
  const live = versions.find((x) => x.status === 'published');
  if (!v) return { kind: 'none', version: null, label: 'No versions', pill: '—', hint: '' };
  const devs = approvedDevices === undefined ? 'all approved devices' : `${approvedDevices} approved device${approvedDevices === 1 ? '' : 's'}`;
  switch (v.status) {
    case 'new':
      return { kind: 'sign', version: v, label: `Sign ${v.version}`, pill: 'Sign', hint: `Downloads the IPA if needed and signs it for ${devs}.` };
    case 'failed':
      return { kind: 'retry', version: v, label: `Retry signing ${v.version}`, pill: 'Retry', hint: 'The last attempt failed. Signing again starts a new job.' };
    case 'downloading':
    case 'signing':
      return { kind: 'busy', version: v, label: `${v.status === 'downloading' ? 'Downloading' : 'Signing'} ${v.version}…`, pill: 'Signing…', hint: 'Job running.' };
    case 'signed':
      return { kind: 'publish', version: v, label: `Publish ${v.version}`, pill: 'Publish', hint: live ? `Replaces ${live.version} for every user.` : 'Makes the app installable.' };
    case 'published':
      return { kind: 'live', version: v, label: `${v.version} is live`, pill: 'Live', hint: 'The newest version is published.' };
    case 'unpublished':
      return { kind: 'sign', version: v, label: `Sign ${v.version} again`, pill: 'Sign again', hint: 'You took it out of the store. Sign it to publish it again.' };
    default:
      return { kind: 'none', version: v, label: v.status, pill: v.status, hint: '' };
  }
}
/** Why a bundle ID override is invalid (as the backend checks it), or null when it is valid or blank. */
export function bundleIdError(s: string): string | null {
  const v = s.trim();
  if (!v) return null;
  if (v.length > 155) return 'At most 155 characters.';
  if (!/^[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$/.test(v)) return 'Use a reverse-DNS ID such as com.example.app: letters, digits, “-” and dots.';
  return null;
}

/** Signed or published versions whose signed file carries another bundle ID than the next sign would use. */
export function staleSigned(app: Pick<AdminApp, 'bundle_id' | 'signing_bundle_id' | 'versions'>): Version[] {
  const want = app.signing_bundle_id || app.bundle_id;
  return app.versions.filter((v) => (v.status === 'signed' || v.status === 'published') && (v.signed_bundle_id || app.bundle_id) !== want);
}

/** Something an admin still has to do. A version taken out on purpose is not. */
export const needsAction = (a: LatestAction) => a.version?.status !== 'unpublished' && (a.kind === 'sign' || a.kind === 'retry' || a.kind === 'publish');

/** A source in the sources list: a real source, or the pseudo-source for uploaded IPAs. */
export interface SourceEntry { key: string; source: Source | null; name: string; url: string; kind: Source['kind'] | 'upload' }

export function sourceEntries(sources: Source[], apps: AdminApp[]): SourceEntry[] {
  const list: SourceEntry[] = [...sources].sort((a, b) => a.name.localeCompare(b.name))
    .map((s) => ({ key: String(s.id), source: s, name: s.name, url: s.url, kind: s.kind }));
  if (apps.some((a) => a.source_ids.includes(null))) {
    list.push({ key: 'uploads', source: null, name: 'Manual uploads', url: 'IPA files uploaded in the browser', kind: 'upload' });
  }
  return list;
}

/** Apps shown under a source key ('all', 'uploads' or a source id). A GitHub source also shows the app it feeds
 *  (sources' app_id) before its first release arrives, e.g. right after linking. */
export function appsIn(key: string, apps: AdminApp[], sources: Source[] = []): AdminApp[] {
  if (key === 'all') return apps;
  const id = key === 'uploads' ? null : Number(key);
  const fed = id === null ? null : sources.find((s) => s.id === id)?.app_id ?? null;
  return apps.filter((a) => a.source_ids.includes(id) || a.id === fed);
}

/** Where an app's updates come from, for the "Link GitHub repo" action (one app, one updating source). */
export type UpdateFeed =
  | { kind: 'github' | 'altstore'; source: Source }
  | { kind: 'placeholder' }
  | { kind: 'none' };
export function updateFeed(app: AdminApp, sources: Source[]): UpdateFeed {
  const gh = sources.find((s) => s.kind === 'github' && s.app_id === app.id);
  if (gh) return { kind: 'github', source: gh };
  if (app.bundle_id.startsWith('github:')) return { kind: 'placeholder' };
  const alt = sources.find((s) => s.kind === 'altstore' && app.source_ids.includes(s.id));
  return alt ? { kind: 'altstore', source: alt } : { kind: 'none' };
}

/** The app's newest version when a release version is not newer than it (same ordering rules), else null. */
export function notNewer(releaseVersion: string, versions: Version[]): Version | null {
  const top = newestFirst(versions)[0];
  if (!top) return null;
  return cmpKey(key(releaseVersion), key(top.version)) <= 0 ? top : null;
}

export type SortKey = 'default' | 'name' | 'date';
export function sortApps(apps: AdminApp[], sort: SortKey, asc: boolean): AdminApp[] {
  const dir = asc ? 1 : -1;
  const date = (a: AdminApp) => {
    const v = newestFirst(a.versions)[0];
    return v ? Date.parse(v.released_at || v.created_at) || 0 : 0;
  };
  const out = apps.map((a, i) => ({ a, i }));
  out.sort((x, y) => sort === 'name' ? x.a.name.localeCompare(y.a.name) * dir
    : sort === 'date' ? (date(x.a) - date(y.a)) * dir : (x.i - y.i) * dir);
  return out.map((x) => x.a);
}

export function fmtSize(n: number | null | undefined): string {
  if (!n) return '—';
  if (n >= 1024 ** 3) return `${(n / 1024 ** 3).toFixed(1)} GB`;
  if (n >= 1024 ** 2) return `${(n / 1024 ** 2).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(n / 1024))} KB`;
}

export function shortDate(s: string | null | undefined): string {
  if (!s) return '—';
  const d = new Date(/Z$|[+-]\d\d:?\d\d$/.test(s) ? s : s + 'Z');
  return isNaN(d.getTime()) ? s : d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
}

export function initials(name: string | null | undefined, email: string): string {
  const src = (name || '').trim() || email.split('@')[0] || '?';
  const parts = src.split(/[\s._-]+/).filter(Boolean);
  return ((parts[0]?.[0] || '?') + (parts.length > 1 ? parts[parts.length - 1][0] : '')).toUpperCase();
}

/** Deterministic avatar colour index 0–5. */
export const hue = (id: number) => ((id % 6) + 6) % 6;

export type Facet = 'all' | 'unassigned' | 'pending' | 'approved' | 'disabled' | 'rejected' | `user:${number}`;
export function facetTest(f: Facet): (d: Device) => boolean {
  if (f === 'all') return () => true;
  if (f === 'unassigned') return (d) => d.user_id === null;
  if (f.startsWith('user:')) { const id = Number(f.slice(5)); return (d) => d.user_id === id; }
  return (d) => d.status === f;
}
export function parseFacet(s: string | null): Facet {
  if (!s) return 'all';
  if (['all', 'unassigned', 'pending', 'approved', 'disabled', 'rejected'].includes(s)) return s as Facet;
  return /^user:\d+$/.test(s) ? (s as Facet) : 'all';
}
