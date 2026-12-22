import { createHash, randomBytes } from 'node:crypto';
import { APIRequestContext, expect, request, test } from '@playwright/test';
import { BACKEND } from '../env';
import { loginPage, uid } from './helpers';

/** Signs in as the iPhone app does (PKCE, dev login); returns a client that uses the token. */
async function appAs(email: string, model: string): Promise<APIRequestContext> {
  const anon = await request.newContext();
  const verifier = randomBytes(32).toString('base64url');
  const challenge = createHash('sha256').update(verifier).digest('base64url');
  const r = await anon.get(`${BACKEND}/auth/app/login`, {
    params: { code_challenge: challenge, state: 'e2e-state-0123456789', email }, maxRedirects: 0,
  });
  const code = new URL(r.headers().location).searchParams.get('code');
  const t = await anon.post(`${BACKEND}/auth/app/token`, { data: { code, code_verifier: verifier, device_model: model } });
  expect(t.ok()).toBeTruthy();
  const { token } = await t.json();
  await anon.dispose();
  return request.newContext({ extraHTTPHeaders: { Authorization: `Bearer ${token}` } });
}

const status = async (app: APIRequestContext) => (await app.get(`${BACKEND}/api/me`)).status();

test('a lost phone is signed out by its owner, another by an admin', async ({ page }) => {
  const run = uid();
  const email = `lost-${run}@example.com`;
  const phone = await appAs(email, 'iPhone18,1');
  const tablet = await appAs(email, 'iPad16,3');
  page.on('dialog', (d) => d.accept());

  await loginPage(page, email);
  await page.goto('/register');
  const rows = page.getByTestId('app-sign-in');
  await expect(rows).toHaveCount(2);
  await rows.filter({ hasText: 'iPhone18,1' }).getByRole('button', { name: 'End' }).click();
  await expect(rows).toHaveCount(1);
  expect(await status(phone)).toBe(401);
  expect(await status(tablet)).toBe(200);

  await loginPage(page, `admin-${run}@example.com`, true);
  await page.goto('/admin/users');
  const card = page.getByRole('article').filter({ hasText: email });
  await card.getByRole('button', { name: '1 app sign-in' }).click();
  await card.getByRole('button', { name: 'End' }).click();
  await expect(card.getByText('No app sign-ins left.')).toBeVisible();
  expect(await status(tablet)).toBe(401);
  await phone.dispose();
  await tablet.dispose();
});
