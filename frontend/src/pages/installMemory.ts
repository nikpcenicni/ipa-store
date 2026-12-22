import type { Device, Version } from '../api';

/**
 * What this browser (so this device) last installed of an app. iOS keeps the old binary when a copy signed
 * differently is installed over it (issue #11), so after a re-sign the user has to delete the app first. The
 * store can't see what is installed on the phone; this is the closest it gets.
 */
export interface Installed { version_id: number; signed_at: string | null; at: string }

const key = (appId: number | string) => `ipa-store.installed.${appId}`;

export function readInstalled(appId: number | string): Installed | null {
  try {
    const raw = window.localStorage.getItem(key(appId));
    const v = raw ? JSON.parse(raw) : null;
    return v && typeof v.version_id === 'number' ? v as Installed : null;
  } catch { return null; }
}

export function rememberInstall(appId: number | string, v: Pick<Version, 'id' | 'signed_at'>) {
  try {
    window.localStorage.setItem(key(appId), JSON.stringify({ version_id: v.id, signed_at: v.signed_at, at: new Date().toISOString() }));
  } catch { /* private mode or storage blocked: the notice just won't show */ }
}

/** True when the same version was re-signed after this device last installed it. */
export function resignedSince(prev: Installed | null, v: Pick<Version, 'id' | 'signed_at'> | null): boolean {
  if (!prev || !v || prev.version_id !== v.id || !v.signed_at) return false;
  if (!prev.signed_at) return true;
  return Date.parse(v.signed_at) > Date.parse(prev.signed_at);
}

/** The user's approved devices this browser may be running on. Safari on an iPad says it is a Mac, and never says which
 *  model it runs on; imported devices have no model. The store checks the choice against what iOS reports later. */
export function devicesHere<T extends Pick<Device, 'status' | 'model'>>(devices: T[], ua: string): T[] {
  const kind = /iPhone/.test(ua) ? 'iPhone' : /iPad|Macintosh/.test(ua) ? 'iPad' : null;
  return kind ? devices.filter((d) => d.status === 'approved' && (!d.model || d.model.startsWith(kind))) : [];
}

const THIS_DEVICE = 'ipa-store.this-device';
export function readThisDevice(): number | null {
  try { return Number(window.localStorage.getItem(THIS_DEVICE)) || null; } catch { return null; }
}
export function rememberThisDevice(id: number | null) {
  try { if (id) window.localStorage.setItem(THIS_DEVICE, String(id)); else window.localStorage.removeItem(THIS_DEVICE); } catch { /* asked again next time */ }
}
