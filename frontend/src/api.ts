export interface Me { id: number; email: string; name: string | null; is_admin: boolean }
export interface Quota { counted: number; limit: number; warn_at: number; warning: boolean; blocked: boolean }
export type DeviceStatus = 'pending' | 'approved' | 'rejected' | 'disabled';
export interface Device {
  /** Only in the user's own list: set while the app sync profile is installed. */
  app_sync?: { last_sync_at: string | null } | null;
  id: number; udid: string; name: string | null; model: string | null; os_version: string | null; ios_version: string | null;
  /** Its last enrollment was signed by an Apple device; null = imported, or enrolled before 0.6. */
  udid_verified: boolean | null;
  serial: string | null; status: DeviceStatus; user_id: number | null; created_at: string;
  approved_at: string | null; user_email?: string | null; claim_email?: string | null;
}
export interface ImportResult {
  imported: number; skipped: { udid: string; reason: string }[]; job_id: number | null; quota: Quota;
}
export interface BulkAssignResult { assigned: number; claimed: number; skipped: { udid: string; reason: string }[] }
export type VersionStatus = 'new' | 'downloading' | 'signing' | 'signed' | 'published' | 'superseded' | 'unpublished' | 'failed';
export interface Version {
  id: number; app_id: number; version: string; build_version: string | null; status: VersionStatus;
  size: number | null; sha256: string | null; source_id: number | null; download_url: string | null;
  /** An admin uploaded its file, also when a source has taken it over since. */
  uploaded: boolean;
  created_at: string; signed_at: string | null; error: string | null; app_name?: string;
  notes: string | null; released_at: string | null;
  /** Bundle ID the signed file carries; null = not signed yet, or signed before this existed (the app's bundle_id). */
  signed_bundle_id: string | null;
}
export type Category = 'developer' | 'entertainment' | 'games' | 'lifestyle' | 'other' | 'photo-video' | 'social' | 'utilities';
export interface RatingSummary { average: number | null; count: number; histogram: Record<'1' | '2' | '3' | '4' | '5', number> }
export interface App {
  id: number; bundle_id: string; name: string; developer: string | null; icon_url: string | null;
  description: string | null; replaces_app: string | null; category: Category | null; rating: RatingSummary;
  published_version: Version | null;
}
export interface Review {
  id: number; app_id: number; rating: number; text: string | null; version: string | null; author: string;
  created_at: string; updated_at: string; mine: boolean;
}
export type ReportKind = 'wont-install' | 'crashes' | 'feature-broken' | 'outdated' | 'other';
export interface Report {
  id: number; app_id: number; app_name: string | null; version: string | null; kind: ReportKind; text: string;
  status: 'open' | 'resolved'; admin_note: string | null; created_at: string; resolved_at: string | null; user_email?: string | null;
}
export type SourceKind = 'altstore' | 'github';
export interface Source {
  id: number; name: string; url: string; last_synced_at: string | null; last_status: string | null; etag: string | null;
  kind: SourceKind; asset_pattern: string | null; include_prereleases: boolean; app_id: number | null;
  /** Sign a new newest version after each sync; auto_publish (needs auto_sign) also publishes it once signed. */
  auto_sign: boolean; auto_publish: boolean;
  last_auto_sync_at: string | null; next_auto_sync_at: string | null;
}
export interface SourceIn {
  kind: SourceKind; name?: string; url: string; asset_pattern?: string; include_prereleases?: boolean;
  auto_sign?: boolean; auto_publish?: boolean;
  /** github only: link the repository to this existing app instead of creating a placeholder app */
  app_id?: number | null;
}
export interface SourcePatch { name?: string; auto_sign?: boolean; auto_publish?: boolean }
export interface GithubPreview {
  repo: string; releases: number; matching: number;
  items: { tag: string; version: string; asset: string; size: number | null; published_at: string | null; prerelease: boolean }[];
}
/** An app with all its versions, newest first (admin only). source_ids: [null] = uploaded, and no source feeds it. */
export interface AdminApp {
  id: number; bundle_id: string; name: string; developer: string | null; icon_url: string | null;
  description: string | null; replaces_app: string | null; source_ids: (number | null)[]; versions: Version[];
  category: Category | null; source_category: Category | null; category_override: boolean;
  /** Bundle ID to sign under instead of bundle_id (zsign -b). resign_needed: a signed file carries another id. */
  signing_bundle_id: string | null; resign_needed: boolean;
  /** Approved devices that have it; synced = read from the device by app sync. */
  installs: { devices: number; synced: number };
}
export interface Install {
  app_id: number; version_id: number | null; version: string | null; build_version: string | null; signed_at: string | null; installed_at: string;
}
export interface InstalledOn {
  device_id: number; device_name: string; model: string; user_name: string | null; user_email: string | null;
  version: string | null; build_version: string | null; is_live: boolean; last_sync_at: string;
}
export interface UserSummary {
  id: number; email: string; name: string | null; is_admin: boolean; created_at: string; last_login_at: string | null;
  devices: Record<DeviceStatus, number>;
  app_sign_ins: number;
}
/** A sign-in of the iPhone and iPad app. */
export interface AppSignIn {
  id: number; device_model: string | null; created_at: string; last_used_at: string | null; expires_at: string; current: boolean;
}
export interface Job {
  id: number; kind: 'sign' | 'resign_all' | 'apple_sync' | 'apple_certificate'; status: 'queued' | 'running' | 'succeeded' | 'failed';
  target_version_id: number | null; created_at: string; started_at: string | null;
  finished_at: string | null; log: string | null; error: string | null;
  /** Queued by source automation ('publish' = publish once signed); null = started by an admin. */
  auto?: 'sign' | 'publish' | null;
}
export interface AuditEntry {
  id: number; created_at: string; actor_user_id: number | null; actor_email: string | null; actor_name: string | null;
  action: string; target: string | null; detail: string | null;
}
export interface AuditPage { items: AuditEntry[]; next_before: number | null }
/** Audit filters as in docs/api-contract.md › Audit log; empty values are left out. */
export interface AuditFilters { action?: string; actor?: string; q?: string; since?: string; until?: string }
export const AUDIT_FILTER_KEYS = ['action', 'actor', 'q', 'since', 'until'] as const;

export function auditQuery(f: AuditFilters, extra: Record<string, string | number | null | undefined> = {}): string {
  const p = new URLSearchParams();
  for (const k of AUDIT_FILTER_KEYS) { const v = (f[k] ?? '').trim(); if (v) p.set(k, v); }
  for (const [k, v] of Object.entries(extra)) if (v !== null && v !== undefined && v !== '') p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : '';
}
/** A backend route: use it as a plain <a href>, never a router link. */
export const auditCsvUrl = (f: AuditFilters) => `/api/admin/audit.csv${auditQuery(f)}`;

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) { super(message); this.status = status; }
}

const MUTATING = new Set(['POST', 'PUT', 'DELETE', 'PATCH']);

export function loginUrl(path: string): string {
  return `/auth/login?next=${encodeURIComponent(path)}`;
}

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method || 'GET').toUpperCase();
  const headers = new Headers(init.headers);
  if (MUTATING.has(method)) headers.set('X-Requested-With', 'ipa-store');
  const res = await fetch(path, { ...init, method, headers, credentials: 'same-origin' });
  if (res.status === 401) {
    const here = window.location.pathname + window.location.search;
    window.location.href = loginUrl(here);
    throw new ApiError(401, 'not authenticated');
  }
  if (!res.ok) {
    let detail = res.statusText || `HTTP ${res.status}`;
    try {
      const body = await res.json();
      if (body && body.detail !== undefined) {
        detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail);
      }
    } catch { /* non-JSON body */ }
    throw new ApiError(res.status, detail);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}
export interface AppleStatus {
  enabled: boolean; auto_sync: boolean; configured: boolean; issues: string[];
  certificate: { id: string | null; serial: string | null; expires_at: string | null; managed: boolean; p12_present: boolean };
  profile: { id: string | null; name: string | null; expires_at: string | null; device_count: number | null; managed: boolean };
  last_sync_at: string | null; last_error: string | null;
}

export interface SigningExpiry {
  expires_at: string | null; source: 'apple' | 'manual' | null; apple_expires_at: string | null;
  manual_expires_at: string | null; days_left: number | null; warning: boolean; expired: boolean;
}
export interface SigningStatus {
  warn_days: number; certificate: SigningExpiry; profile: SigningExpiry;
  /** The MDM push certificate of app sync; null while app sync is off. */
  push_certificate: SigningExpiry | null;
  profile_present: boolean; profile_changed: boolean; last_resign_at: string | null;
}
/** Only the keys present are changed; null clears a date. Dates are ISO-8601 (YYYY-MM-DD). */
export interface SigningExpiryIn {
  certificate_expires_at?: string | null; profile_expires_at?: string | null; push_certificate_expires_at?: string | null;
}

const json = (body: unknown): RequestInit => ({
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
});

export const api = {
  logout: () => request<{ redirect: string | null }>('/auth/logout', { method: 'POST' }),
  me: () => request<Me>('/api/me'),
  myDevices: () => request<Device[]>('/api/devices/mine'),
  renameMyDevice: (id: number, name: string) =>
    request<Device>(`/api/devices/${id}`, { method: 'PATCH', ...json({ name }) }),
  apps: () => request<App[]>('/api/apps'),
  app: (id: number | string) => request<App>(`/api/apps/${id}`),
  reviews: (id: number | string) => request<{ summary: RatingSummary; mine: Review | null; reviews: Review[] }>(`/api/apps/${id}/reviews`),
  putReview: (id: number | string, rating: number, text: string) =>
    request<Review>(`/api/apps/${id}/review`, { method: 'PUT', ...json({ rating, text }) }),
  deleteReview: (id: number | string) => request<void>(`/api/apps/${id}/review`, { method: 'DELETE' }),
  report: (id: number | string, kind: ReportKind, text: string) =>
    request<Report>(`/api/apps/${id}/reports`, { method: 'POST', ...json({ kind, text }) }),
  myReports: () => request<Report[]>('/api/reports/mine'),
  adminReports: (status?: 'open' | 'resolved') => request<Report[]>(`/api/admin/reports${status ? `?status=${status}` : ''}`),
  resolveReport: (id: number, note: string) =>
    request<Report>(`/api/admin/reports/${id}/resolve`, { method: 'POST', ...json({ note: note.trim() || null }) }),
  reopenReport: (id: number) => request<Report>(`/api/admin/reports/${id}/reopen`, { method: 'POST' }),
  unpublishVersion: (id: number) => request<Version>(`/api/admin/versions/${id}/unpublish`, { method: 'POST' }),
  adminDeleteReview: (id: number) => request<void>(`/api/admin/reviews/${id}`, { method: 'DELETE' }),
  installLink: (id: number | string, deviceId: number | null = null) =>
    request<{ itms_url: string; manifest_url: string; expires_at: string }>(`/api/apps/${id}/install-link`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ device_id: deviceId }),
    }),
  installDevice: (token: string) => request<{ device_id: number | null }>(`/api/install-device?t=${encodeURIComponent(token)}`),
  installs: (deviceId: number) => request<Install[]>(`/api/installs?device_id=${deviceId}`),
  appInstalls: (id: number) => request<{ devices: number; synced: number; on: InstalledOn[] }>(`/api/admin/apps/${id}/installs`),
  appSync: () => request<{ available: boolean }>('/api/app-sync'),
  adminDevices: () => request<{ devices: Device[]; quota: Quota }>('/api/admin/devices'),
  approve: (id: number) =>
    request<{ device: Device; job_id: number | null; quota: Quota }>(`/api/admin/devices/${id}/approve`, { method: 'POST' }),
  reject: (id: number) => request<Device>(`/api/admin/devices/${id}/reject`, { method: 'POST' }),
  disable: (id: number) => request<Device>(`/api/admin/devices/${id}/disable`, { method: 'POST' }),
  importDevices: (file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return request<ImportResult>('/api/admin/devices/import', { method: 'POST', body: fd });
  },
  importAppleDevices: () => request<ImportResult>('/api/admin/devices/import-apple', { method: 'POST' }),
  assignDevices: (file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return request<BulkAssignResult>('/api/admin/devices/assign-bulk', { method: 'POST', body: fd });
  },
  renameDevice: (id: number, name: string) =>
    request<Device>(`/api/admin/devices/${id}`, { method: 'PATCH', ...json({ name }) }),
  assignDevice: (id: number, email: string | null) =>
    request<Device>(`/api/admin/devices/${id}/assign`, { method: 'POST', ...json({ email }) }),
  resignAll: () => request<{ job_id: number }>('/api/admin/resign-all', { method: 'POST' }),
  signingStatus: () => request<SigningStatus>('/api/admin/signing/status'),
  setSigningExpiry: (body: SigningExpiryIn) =>
    request<SigningStatus>('/api/admin/signing/expiry', { method: 'PUT', ...json(body) }),
  appleStatus: () =>request<AppleStatus>('/api/admin/apple/status'),
  appleSync: () => request<{ job_id: number }>('/api/admin/apple/sync', { method: 'POST' }),
  appleCertificate: () => request<{ job_id: number }>('/api/admin/apple/certificate', { method: 'POST' }),
  jobs: (limit = 20) => request<Job[]>(`/api/admin/jobs?limit=${limit}`),
  audit: (f: AuditFilters, before?: number | null, limit = 50) =>
    request<AuditPage>(`/api/admin/audit${auditQuery(f, { before, limit })}`),
  sources: () => request<Source[]>('/api/admin/sources'),
  addSource: (body: SourceIn) => request<Source>('/api/admin/sources', { method: 'POST', ...json(body) }),
  /** A GitHub source bound to an existing app: its releases become versions of that app. */
  linkGithub: (app_id: number, url: string, asset_pattern: string, include_prereleases: boolean) =>
    request<Source>('/api/admin/sources', { method: 'POST', ...json({ kind: 'github', url, asset_pattern, include_prereleases, app_id }) }),
  githubPreview: (url: string, asset_pattern: string, include_prereleases: boolean) =>
    request<GithubPreview>('/api/admin/sources/github/preview', { method: 'POST', ...json({ url, asset_pattern, include_prereleases }) }),
  adminApps: () => request<AdminApp[]>('/api/admin/apps'),
  updateApp: (id: number, body: { replaces_app?: string | null; category?: Category | null; signing_bundle_id?: string | null }) =>
    request<AdminApp>(`/api/admin/apps/${id}`, { method: 'PATCH', ...json(body) }),
  users: () => request<UserSummary[]>('/api/admin/users'),
  appSignIns: () => request<AppSignIn[]>('/api/app-sign-ins'),
  endAppSignIn: (id: number) => request<void>(`/api/app-sign-ins/${id}`, { method: 'DELETE' }),
  userAppSignIns: (userId: number) => request<AppSignIn[]>(`/api/admin/users/${userId}/app-sign-ins`),
  endUserAppSignIn: (userId: number, id: number) =>
    request<void>(`/api/admin/users/${userId}/app-sign-ins/${id}`, { method: 'DELETE' }),
  updateSource: (id: number, body: SourcePatch) =>
    request<Source>(`/api/admin/sources/${id}`, { method: 'PATCH', ...json(body) }),
  deleteSource: (id: number) => request<void>(`/api/admin/sources/${id}`, { method: 'DELETE' }),
  syncSource: (id: number) =>
    request<{ new_versions: number; not_modified: boolean; auto_sign_jobs: number[] }>(`/api/admin/sources/${id}/sync`, { method: 'POST' }),
  versions: (status?: string) =>
    request<Version[]>(`/api/admin/versions${status && status !== 'all' ? `?status=${encodeURIComponent(status)}` : ''}`),
  signVersion: (id: number) => request<{ job_id: number }>(`/api/admin/versions/${id}/sign`, { method: 'POST' }),
  publishVersion: (id: number) => request<Version>(`/api/admin/versions/${id}/publish`, { method: 'POST' }),
  upload: (file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return request<Version>('/api/admin/apps/upload', { method: 'POST', body: fd });
  },
};
