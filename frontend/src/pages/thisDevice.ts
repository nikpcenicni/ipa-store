import { useEffect, useState } from 'react';
import type { Device } from '../api';

/**
 * Which of the user's registered devices this browser runs on. Safari never says: it gives neither the UDID nor the
 * model. So, in order: what this browser learned earlier (the user chose, enrollment or the app named the device, or iOS
 * named its model during an install), the only device of this kind, the only one with this screen, else ask. The store
 * checks the result against the model iOS reports during the install.
 */

/** Screen size in points (portrait) and pixel ratio → models. From Xcode's device profiles, plus the cellular and memory
 *  variants of each. A model that is missing here is never ruled out. */
const SCREENS: Record<string, string> = {
  '320x568@2': 'iPhone8,4 iPod9,1',
  '375x667@2': 'iPhone8,1 iPhone9,1 iPhone9,3 iPhone10,1 iPhone10,4 iPhone12,8 iPhone14,6',
  '414x736@3': 'iPhone8,2 iPhone9,2 iPhone9,4 iPhone10,2 iPhone10,5',
  '375x812@3': 'iPhone10,3 iPhone10,6 iPhone11,2 iPhone12,3 iPhone13,1 iPhone14,4', // the minis scale 375x812 down
  '414x896@2': 'iPhone11,8 iPhone12,1',
  '414x896@3': 'iPhone11,4 iPhone11,6 iPhone12,5',
  '390x844@3': 'iPhone13,2 iPhone13,3 iPhone14,2 iPhone14,5 iPhone14,7 iPhone17,5',
  '428x926@3': 'iPhone13,4 iPhone14,3 iPhone14,8',
  '393x852@3': 'iPhone15,2 iPhone15,4 iPhone16,1 iPhone17,3',
  '430x932@3': 'iPhone15,3 iPhone15,5 iPhone16,2 iPhone17,4',
  '402x874@3': 'iPhone17,1 iPhone18,1 iPhone18,3',
  '420x912@3': 'iPhone18,4',
  '440x956@3': 'iPhone17,2 iPhone18,2',
  '744x1133@2': 'iPad14,1 iPad14,2 iPad16,1 iPad16,2',
  '768x1024@2': 'iPad5,1 iPad5,2 iPad5,3 iPad5,4 iPad6,3 iPad6,4 iPad6,11 iPad6,12 iPad7,5 iPad7,6 iPad11,1 iPad11,2',
  '810x1080@2': 'iPad7,11 iPad7,12 iPad11,6 iPad11,7 iPad12,1 iPad12,2',
  '820x1180@2': 'iPad13,1 iPad13,2 iPad13,16 iPad13,17 iPad13,18 iPad13,19 iPad14,8 iPad14,9 iPad15,3 iPad15,4 iPad15,7 iPad15,8',
  '834x1112@2': 'iPad7,3 iPad7,4 iPad11,3 iPad11,4',
  '834x1194@2': 'iPad8,1 iPad8,2 iPad8,3 iPad8,4 iPad8,9 iPad8,10 iPad13,4 iPad13,5 iPad13,6 iPad13,7 iPad14,3 iPad14,4',
  '834x1210@2': 'iPad16,3 iPad16,4 iPad17,1 iPad17,2',
  '1024x1366@2': 'iPad6,7 iPad6,8 iPad7,1 iPad7,2 iPad8,5 iPad8,6 iPad8,7 iPad8,8 iPad8,11 iPad8,12 iPad13,8 iPad13,9 iPad13,10 iPad13,11 iPad14,5 iPad14,6 iPad14,10 iPad14,11 iPad15,5 iPad15,6',
  '1032x1376@2': 'iPad16,5 iPad16,6 iPad17,3 iPad17,4',
};
const SCREEN_OF = new Map(Object.entries(SCREENS).flatMap(([s, models]) => models.split(' ').map((m) => [m, s] as const)));

export interface Browser { ua: string; touch: boolean; width: number; height: number; ratio: number }
export const thisBrowser = (): Browser => ({
  ua: navigator.userAgent, touch: 'ontouchend' in document, width: window.screen.width, height: window.screen.height, ratio: window.devicePixelRatio,
});

type Candidate = Pick<Device, 'id' | 'status' | 'model'>;

/** The approved devices this browser may be running on. Safari on an iPad says it is a Mac. */
export function devicesHere<T extends Candidate>(devices: T[], b: Browser): T[] {
  const kind = /iPhone/.test(b.ua) ? 'iPhone' : /iPad/.test(b.ua) || (/Macintosh/.test(b.ua) && b.touch) ? 'iPad' : null;
  if (!kind) return [];
  const sameKind = devices.filter((d) => d.status === 'approved' && (!d.model || d.model.startsWith(kind)));
  const screen = `${Math.min(b.width, b.height)}x${Math.max(b.width, b.height)}@${b.ratio}`;
  const fits = sameKind.filter((d) => (SCREEN_OF.get(d.model ?? '') ?? screen) === screen);
  // Display Zoom changes the size: when nothing fits, the screen says nothing
  return fits.length > 0 ? fits : sameKind;
}

export function findThisDevice<T extends Candidate>(devices: T[], b: Browser, known: number | null): { device: T | null; candidates: T[] } {
  const candidates = devicesHere(devices, b);
  return { candidates, device: candidates.find((d) => d.id === known) ?? (candidates.length === 1 ? candidates[0] : null) };
}

const KEY = 'ipa-store.this-device';
export function readThisDevice(): number | null {
  try { return Number(window.localStorage.getItem(KEY)) || null; } catch { return null; }
}
export function rememberThisDevice(id: number | null) {
  try { if (id) window.localStorage.setItem(KEY, String(id)); else window.localStorage.removeItem(KEY); } catch { /* found or asked again next time */ }
}

/** `?device=<id>` is added where the device is certain: by enrollment, which iOS sends back to this browser, and by the
 *  app. It only ever picks among the user's own devices. Runs before the router reads the address. */
export function adoptDeviceFromUrl() {
  const url = new URL(window.location.href);
  const id = url.searchParams.get('device');
  if (id === null) return;
  if (/^\d{1,9}$/.test(id)) rememberThisDevice(Number(id));
  url.searchParams.delete('device');
  window.history.replaceState(window.history.state, '', url.pathname + url.search + url.hash);
}

export function useThisDevice(devices: Device[] | null) {
  const [known, setKnown] = useState<number | null>(readThisDevice);
  const [browser] = useState(thisBrowser);
  const learn = (id: number | null) => { rememberThisDevice(id); setKnown(id); };
  // another tab may have learned it meanwhile
  useEffect(() => {
    const sync = () => setKnown(readThisDevice());
    window.addEventListener('storage', sync);
    return () => window.removeEventListener('storage', sync);
  }, []);
  return { ...findThisDevice(devices ?? [], browser, known), learn };
}
