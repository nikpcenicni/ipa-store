import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { APIRequestContext, expect, Page, request } from '@playwright/test';
import { BACKEND, FRONTEND, PYTHON } from '../env';

const REPO = join(import.meta.dirname, '..', '..');

/** A short suffix so every test run creates its own users, devices and app versions. */
export const uid = () => `${Date.now().toString(36)}${Math.floor(Math.random() * 1e6).toString(36)}`;

/** A random UDID in the modern 8-16 hex format the backend accepts. */
export function randomUdid(): string {
  const hex = (n: number) => Array.from({ length: n }, () => Math.floor(Math.random() * 16).toString(16)).join('').toUpperCase();
  return `00008030-${hex(16)}`;
}

/** An API client logged in through the dev login (via the frontend's proxy, like the browser). */
export async function apiAs(email: string, admin = false): Promise<APIRequestContext> {
  // The CSRF guard wants this header on mutating requests; sending it on every request is harmless.
  const ctx = await request.newContext({ baseURL: FRONTEND, extraHTTPHeaders: { 'X-Requested-With': 'ipa-store' } });
  const r = await ctx.get(`/auth/dev-login?email=${encodeURIComponent(email)}${admin ? '&admin=1' : ''}`, { maxRedirects: 0 });
  expect(r.status(), 'dev login (is ALLOW_DEV_LOGIN=1?)').toBe(302);
  return ctx;
}

/** Log the browser in with the dev login; lands on the Apps page. */
export async function loginPage(page: Page, email: string, admin = false) {
  await page.goto(`/auth/dev-login?email=${encodeURIComponent(email)}${admin ? '&admin=1' : ''}`);
  await expect(page.getByRole('heading', { level: 1, name: 'Apps' })).toBeVisible();
}

/**
 * Enroll a device for the logged-in user the way iOS does: fetch the registration profile, then POST a
 * PKCS7-wrapped plist to its single-use /register/udid URL (same fake body as backend/tests/conftest.py).
 * Returns the device id from the admin list.
 */
export async function enrollDevice(user: APIRequestContext, admin: APIRequestContext, udid: string, name: string,
  model = 'iPhone14,5'): Promise<number> {
  const prof = await user.get('/register/profile');
  expect(prof.ok()).toBeTruthy();
  const xml = (await prof.body()).toString('utf8');
  const m = /<key>URL<\/key>\s*<string>([^<]+)<\/string>/.exec(xml);
  expect(m, 'profile contains the /register/udid URL').toBeTruthy();
  const token = new URL(m![1].replace(/&amp;/g, '&')).searchParams.get('token');
  expect(token).toBeTruthy();

  const plist = `<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>UDID</key><string>${udid}</string>
<key>PRODUCT</key><string>${model}</string>
<key>VERSION</key><string>21E236</string>
<key>DEVICE_NAME</key><string>${name}</string>
</dict></plist>`;
  const body = Buffer.concat([
    Buffer.from([0x30, 0x82, 0x0b, 0xff, 0x06, 0x09, 0x2a, 0x86, 0x48, 0x86, 0xf7, 0x0d, 0x01, 0x07, 0x02, 0xa0, 0x82]),
    Buffer.from(plist, 'utf8'),
    Buffer.from([0x30, 0x82, 0x01, 0x0a, 0x00, 0xff, 0xfe]),
  ]);
  // Straight to the backend: the token is the credential, no session needed.
  const anon = await request.newContext();
  const r = await anon.post(`${BACKEND}/register/udid?token=${encodeURIComponent(token!)}`, {
    data: body, headers: { 'Content-Type': 'application/pkcs7-signature' }, maxRedirects: 0,
  });
  expect(r.status(), 'UDID callback redirects').toBe(301);
  await anon.dispose();
  return deviceId(admin, udid);
}

export async function deviceId(admin: APIRequestContext, udid: string): Promise<number> {
  const r = await admin.get('/api/admin/devices');
  expect(r.ok()).toBeTruthy();
  const d = (await r.json()).devices.find((x: { udid: string }) => x.udid.toUpperCase() === udid.toUpperCase());
  expect(d, `device ${udid} is listed`).toBeTruthy();
  return d.id;
}

/** Build the tiny test IPA with scripts/make-test-source.py and return its bytes. */
export function makeTestIpa(outDir: string, version: string): Buffer {
  execFileSync(PYTHON, [join(REPO, 'scripts', 'make-test-source.py'), '--out-dir', outDir, '--ipa', '--version', version],
    { stdio: 'pipe' });
  return readFileSync(join(outDir, `Test-${version}.ipa`));
}

/** Upload, sign (fake zsign) and publish an IPA as admin. Returns the app id. */
export async function publishIpa(admin: APIRequestContext, ipa: Buffer, filename: string): Promise<number> {
  const up = await admin.post('/api/admin/apps/upload', {
    multipart: { file: { name: filename, mimeType: 'application/octet-stream', buffer: ipa } },
  });
  expect(up.status(), await up.text()).toBe(201);
  const { id: versionId, app_id: appId } = await up.json();

  const sign = await admin.post(`/api/admin/versions/${versionId}/sign`);
  expect(sign.status()).toBe(202);
  await expect.poll(async () => {
    const v = (await (await admin.get('/api/admin/versions')).json()).find((x: { id: number }) => x.id === versionId);
    return v?.status;
  }, { message: 'version is signed', timeout: 30_000 }).toBe('signed');

  const pub = await admin.post(`/api/admin/versions/${versionId}/publish`);
  expect(pub.status()).toBe(200);
  return appId;
}

/** True when the page is wider than the viewport (something scrolls sideways). */
export async function overflowsHorizontally(page: Page): Promise<boolean> {
  return page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth);
}
