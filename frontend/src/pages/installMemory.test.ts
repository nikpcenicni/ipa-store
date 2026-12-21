import { describe, expect, it } from 'vitest';
import { resignedSince } from './installMemory';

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
