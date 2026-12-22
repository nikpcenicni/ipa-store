import { describe, expect, it } from 'vitest';
import { devicesHere, resignedSince } from './installMemory';

describe('re-signed since this device installed', () => {
  const prev = { version_id: 5, signed_at: '2026-12-01T10:00:00Z', at: '2026-12-01T11:00:00Z' };
  it('flags the same version signed again later', () => {
    expect(resignedSince(prev, { id: 5, signed_at: '2026-12-20T09:00:00Z' })).toBe(true);
  });
  it('ignores an unchanged signature, a different version, or no history', () => {
    expect(resignedSince(prev, { id: 5, signed_at: '2026-12-01T10:00:00Z' })).toBe(false);
    expect(resignedSince(prev, { id: 6, signed_at: '2026-12-20T09:00:00Z' })).toBe(false);
    expect(resignedSince(null, { id: 5, signed_at: '2026-12-20T09:00:00Z' })).toBe(false);
    expect(resignedSince(prev, null)).toBe(false);
  });
});

describe('devices this browser may run on', () => {
  const d = (model: string | null, status = 'approved') => ({ model, status }) as { model: string | null; status: 'approved' };
  const list = [d('iPhone18,1'), d('iPad13,4'), d(null), d('iPhone17,3', 'pending')];
  it('keeps approved devices of the same kind, and those without a model', () => {
    expect(devicesHere(list, 'Mozilla/5.0 (iPhone; CPU iPhone OS 26_2 like Mac OS X)')).toEqual([list[0], list[2]]);
    expect(devicesHere(list, 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)')).toEqual([list[1], list[2]]);
    expect(devicesHere(list, 'Mozilla/5.0 (Windows NT 10.0)')).toEqual([]);
  });
});
