import type { App, Category, Install, ReportKind } from './api';
import { compareVersions } from './admin/model';

export const CATEGORY_LABELS: Record<Category, string> = {
  games: 'Games', entertainment: 'Entertainment', 'photo-video': 'Photo & Video', social: 'Social',
  utilities: 'Utilities', lifestyle: 'Lifestyle', developer: 'Developer', other: 'Other',
};
/** Display order: most common first; apps without a category come last. */
export const CATEGORY_ORDER: Category[] = ['games', 'entertainment', 'photo-video', 'social', 'utilities', 'lifestyle', 'developer', 'other'];
export const categoryLabel = (c: Category | null) => (c ? CATEGORY_LABELS[c] : 'More apps');

export const REPORT_KINDS: Record<ReportKind, string> = {
  'wont-install': 'Won’t install', crashes: 'Crashes or won’t open', 'feature-broken': 'A feature doesn’t work',
  outdated: 'Newer version available', other: 'Something else',
};

export type AppSort = 'name' | 'rating' | 'updated';

const updated = (a: App) => {
  const v = a.published_version;
  return v ? Date.parse(v.signed_at || v.released_at || v.created_at) || 0 : 0;
};

export function filterApps(apps: App[], q: string, cat: Category | 'all' | 'none'): App[] {
  const needle = q.trim().toLowerCase();
  return apps.filter((a) => (cat === 'all' || (cat === 'none' ? a.category === null : a.category === cat))
    && (!needle || `${a.name} ${a.developer ?? ''} ${a.description ?? ''}`.toLowerCase().includes(needle)));
}

export function sortApps(apps: App[], sort: AppSort): App[] {
  const byName = (x: App, y: App) => x.name.localeCompare(y.name);
  return [...apps].sort(sort === 'name' ? byName
    : sort === 'rating' ? (x, y) => (y.rating.average ?? -1) - (x.rating.average ?? -1) || y.rating.count - x.rating.count || byName(x, y)
      : (x, y) => updated(y) - updated(x) || byName(x, y));
}

/** Categories present, in display order, with counts; null = apps without a category. */
export function categoryCounts(apps: App[]): { cat: Category | null; n: number }[] {
  const out: { cat: Category | null; n: number }[] = [];
  for (const c of CATEGORY_ORDER) {
    const n = apps.filter((a) => a.category === c).length;
    if (n) out.push({ cat: c, n });
  }
  const none = apps.filter((a) => a.category === null).length;
  if (none) out.push({ cat: null, n: none });
  return out;
}

/** "New" for 14 days after the published build was signed. */
export function isNew(a: App, now = Date.now()): boolean {
  const s = a.published_version?.signed_at;
  if (!s) return false;
  const t = Date.parse(/Z$|[+-]\d\d:?\d\d$/.test(s) ? s : s + 'Z');
  return now - t < 14 * 86400e3;
}

export type Installed = 'no' | 'yes' | 'update';
export type InstallFilter = 'all' | 'installed' | 'not-installed';

/** What this device has of an app, by the store's record of it (docs/api-contract.md › Installs). */
export function installedState(app: App, record: Install | undefined): Installed {
  const live = app.published_version;
  if (!record || !live) return 'no';
  if (record.version_id === live.id) return 'yes';
  if (record.version === null) return 'update'; // an older one the store can't name
  const newer = compareVersions({ ...live, id: 0 }, { version: record.version, build_version: record.build_version, id: 0 }) > 0;
  return newer ? 'update' : 'yes';
}

/** Installed apps start with the ones to update. */
export function filterInstalled(apps: App[], filter: InstallFilter, state: (a: App) => Installed): App[] {
  if (filter === 'not-installed') return apps.filter((a) => state(a) === 'no');
  if (filter !== 'installed') return apps;
  return [...apps.filter((a) => state(a) === 'update'), ...apps.filter((a) => state(a) === 'yes')];
}
