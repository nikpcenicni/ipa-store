import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, Device } from './api';

export function errMsg(e: unknown): string {
  return e instanceof Error ? e.message : String(e);
}
export const isForbidden = (e: unknown) => e instanceof ApiError && e.status === 403;

/** Whether this user can install: an approved device; only pending ones (waiting for the admin); or none usable. */
export type InstallState = 'approved' | 'pending' | 'none';
export function installState(devices: Pick<Device, 'status'>[]): InstallState {
  if (devices.some((d) => d.status === 'approved')) return 'approved';
  if (devices.some((d) => d.status === 'pending')) return 'pending';
  return 'none';
}

/** Where to go after logout: the IdP's end-session URL the backend returned (http/https), a relative path, else "/". */
export function logoutTarget(redirect: string | null | undefined): string {
  if (!redirect) return '/';
  if (redirect.startsWith('/') && !redirect.startsWith('//') && !redirect.includes('\\')) return redirect;
  try {
    const u = new URL(redirect);
    if (u.protocol === 'https:' || u.protocol === 'http:') return u.href;
  } catch { /* not a URL */ }
  return '/';
}

/** "iOS 18.2" when the build is known, else the raw build the device reported. */
export function osLabel(d: { os_version: string | null; ios_version: string | null }): string {
  if (d.ios_version) return `iOS ${d.ios_version}`;
  return d.os_version ? `Build ${d.os_version}` : '';
}

/** Ask for a new device name; null when cancelled or unchanged. Apple's limit is 50 characters. */
export function askDeviceName(current: string | null): string | null {
  const input = prompt('Device name (up to 50 characters). This only changes the name in this store, not in the Apple Developer account.', current || '');
  if (input === null) return null;
  const name = input.trim();
  return name && name !== (current || '') ? name : null;
}

export function fmtDate(s: string | null | undefined): string {
  if (!s) return '—';
  const d = new Date(s.endsWith('Z') || /[+-]\d\d:?\d\d$/.test(s) ? s : s + 'Z');
  return isNaN(d.getTime()) ? s : d.toLocaleString();
}

export function Badge({ status }: { status: string }) {
  return <span className={`badge b-${status}`}>{status}</span>;
}

export function NotAuthorized() {
  return <div className="banner err"><strong>Not authorized.</strong> This page is for administrators only.</div>;
}

/** Load data on mount and whenever `dep` changes; reload() refetches. 403 sets `forbidden`. */
export function useLoad<T>(fn: () => Promise<T>, dep: unknown = null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [forbidden, setForbidden] = useState(false);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const reload = useCallback(() =>
    fnRef.current().then((d) => { setData(d); setError(null); }).catch((e) => {
      if (isForbidden(e)) setForbidden(true); else setError(errMsg(e));
    }), []);
  useEffect(() => { reload(); }, [reload, dep]);
  return { data, error, forbidden, reload };
}
