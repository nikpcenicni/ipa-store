import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { adoptDeviceFromUrl, Browser, devicesHere, findThisDevice } from './thisDevice';

const IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X)';
const MAC = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)';
const on = (ua: string, width: number, height: number, ratio = 3, touch = true): Browser => ({ ua, width, height, ratio, touch });
const d = (id: number, model: string | null, status: 'approved' | 'pending' = 'approved') => ({ id, model, status });
const pro17 = d(1, 'iPhone18,1'), plain16 = d(2, 'iPhone17,3'), ipad = d(3, 'iPad13,4'), base17 = d(4, 'iPhone18,3');
const all = [pro17, plain16, ipad];

describe('which device this browser runs on', () => {
  it('tells iPhones apart by their screen, in any orientation', () => {
    expect(findThisDevice(all, on(IPHONE, 402, 874), null).device).toBe(pro17);
    expect(findThisDevice(all, on(IPHONE, 852, 393), null).device).toBe(plain16);
  });
  it('knows an iPad that says it is a Mac, but not a real Mac', () => {
    expect(findThisDevice(all, on(MAC, 834, 1194, 2), null).device).toBe(ipad);
    expect(findThisDevice(all, on(MAC, 1512, 982, 2, false), null)).toEqual({ device: null, candidates: [] });
  });
  it('asks when screens are the same, and keeps the answer', () => {
    const both = [pro17, base17];
    expect(findThisDevice(both, on(IPHONE, 402, 874), null)).toEqual({ device: null, candidates: both });
    expect(findThisDevice(both, on(IPHONE, 402, 874), 4).device).toBe(base17);
  });
  it('ignores a remembered device that cannot be this one', () => {
    expect(findThisDevice(all, on(IPHONE, 402, 874), 3).device).toBe(pro17);
    expect(findThisDevice(all, on(IPHONE, 402, 874), 99).device).toBe(pro17);
  });
  it('never rules out unknown or missing models, and ignores a zoomed screen', () => {
    const future = d(5, 'iPhone25,1'), imported = d(6, null);
    expect(devicesHere([pro17, plain16, future, imported], on(IPHONE, 402, 874))).toEqual([pro17, future, imported]);
    expect(devicesHere([pro17, plain16], on(IPHONE, 320, 693))).toEqual([pro17, plain16]);
  });
  it('leaves out devices that are not approved', () => {
    expect(devicesHere([d(7, 'iPhone18,1', 'pending')], on(IPHONE, 402, 874))).toEqual([]);
  });
});

describe('?device= in the address', () => {
  const store = new Map<string, string>();
  const replaceState = vi.fn();
  const visit = (href: string) => vi.stubGlobal('window', {
    location: { href }, history: { state: null, replaceState },
    localStorage: { setItem: (k: string, v: string) => store.set(k, v), getItem: (k: string) => store.get(k) ?? null, removeItem: (k: string) => store.delete(k) },
  });
  beforeEach(() => { store.clear(); replaceState.mockClear(); });
  afterEach(() => { vi.unstubAllGlobals(); });

  it('is remembered and removed', () => {
    visit('https://s.example/register?status=linked&device=12');
    adoptDeviceFromUrl();
    expect([...store.values()]).toEqual(['12']);
    expect(replaceState).toHaveBeenCalledWith(null, '', '/register?status=linked');
  });
  it('is dropped when it is not an id', () => {
    visit('https://s.example/apps?device=%3Cb%3E');
    adoptDeviceFromUrl();
    expect(store.size).toBe(0);
    expect(replaceState).toHaveBeenCalledWith(null, '', '/apps');
  });
});
