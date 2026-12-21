import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { loginUrl, request } from './api';

describe('api.request', () => {
  const loc = { pathname: '/admin/devices', search: '?x=1', href: '' };
  beforeEach(() => { vi.stubGlobal('window', { location: loc }); loc.href = ''; });
  afterEach(() => vi.unstubAllGlobals());

  it('adds CSRF header on POST only', async () => {
    const f = vi.fn().mockImplementation(async () => new Response('{}', { status: 200 }));
    vi.stubGlobal('fetch', f);
    await request('/api/x', { method: 'POST' });
    await request('/api/x');
    expect(new Headers(f.mock.calls[0][1].headers).get('X-Requested-With')).toBe('ipa-store');
    expect(new Headers(f.mock.calls[1][1].headers).get('X-Requested-With')).toBeNull();
    expect(f.mock.calls[0][1].credentials).toBe('same-origin');
  });

  it('redirects to login on 401', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{}', { status: 401 })));
    await expect(request('/api/me')).rejects.toThrow();
    expect(loc.href).toBe(loginUrl('/admin/devices?x=1'));
  });
});
