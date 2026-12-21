import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { api, loginUrl, request } from './api';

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

  it('logs out with a POST carrying the CSRF header', async () => {
    const f = vi.fn().mockImplementation(async () => new Response(null, { status: 204 }));
    vi.stubGlobal('fetch', f);
    await api.logout();
    expect(f.mock.calls[0][0]).toBe('/auth/logout');
    expect(f.mock.calls[0][1].method).toBe('POST');
    expect(new Headers(f.mock.calls[0][1].headers).get('X-Requested-With')).toBe('ipa-store');
  });

  it('redirects to login on 401', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{}', { status: 401 })));
    await expect(request('/api/me')).rejects.toThrow();
    expect(loc.href).toBe(loginUrl('/admin/devices?x=1'));
  });
});

describe('device linking calls', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('assign sends the email as JSON, null to unassign', async () => {
    const f = vi.fn().mockImplementation(async () => new Response('{}', { status: 200 }));
    vi.stubGlobal('fetch', f);
    const { api } = await import('./api');
    await api.assignDevice(7, 'a@example.com');
    await api.assignDevice(7, null);
    expect(f.mock.calls[0][0]).toBe('/api/admin/devices/7/assign');
    expect(JSON.parse(f.mock.calls[0][1].body)).toEqual({ email: 'a@example.com' });
    expect(JSON.parse(f.mock.calls[1][1].body)).toEqual({ email: null });
  });

  it('rename sends PATCH with the CSRF header, for users and admins', async () => {
    const f = vi.fn().mockImplementation(async () => new Response('{"id":3,"name":"New"}', { status: 200 }));
    vi.stubGlobal('fetch', f);
    const { api } = await import('./api');
    await api.renameMyDevice(3, 'New');
    await api.renameDevice(4, 'Other');
    expect(f.mock.calls[0][0]).toBe('/api/devices/3');
    expect(f.mock.calls[1][0]).toBe('/api/admin/devices/4');
    expect(f.mock.calls[0][1].method).toBe('PATCH');
    expect(JSON.parse(f.mock.calls[1][1].body)).toEqual({ name: 'Other' });
    expect(new Headers(f.mock.calls[0][1].headers).get('X-Requested-With')).toBe('ipa-store');
  });

  it('bulk assign uploads the file as multipart', async () => {
    const f = vi.fn().mockImplementation(async () => new Response('{"assigned":1,"claimed":2,"skipped":[]}', { status: 200 }));
    vi.stubGlobal('fetch', f);
    const { api } = await import('./api');
    const r = await api.assignDevices(new File(['x'], 'a.csv'));
    expect(r.claimed).toBe(2);
    expect(f.mock.calls[0][0]).toBe('/api/admin/devices/assign-bulk');
    expect(f.mock.calls[0][1].body).toBeInstanceOf(FormData);
    expect(new Headers(f.mock.calls[0][1].headers).get('X-Requested-With')).toBe('ipa-store');
  });

  it('import uploads the file as multipart', async () => {
    const f = vi.fn().mockImplementation(async () => new Response('{"imported":1,"skipped":[],"job_id":null}', { status: 200 }));
    vi.stubGlobal('fetch', f);
    const { api } = await import('./api');
    const r = await api.importDevices(new File(['x'], 'd.txt'));
    expect(r.imported).toBe(1);
    expect(f.mock.calls[0][1].body).toBeInstanceOf(FormData);
    expect(new Headers(f.mock.calls[0][1].headers).get('X-Requested-With')).toBe('ipa-store');
  });
});
