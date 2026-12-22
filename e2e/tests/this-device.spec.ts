import { APIRequestContext, Browser, expect, test } from '@playwright/test';
import { FRONTEND } from '../env';
import { apiAs, enrollDevice, loginPage, makeTestIpa, publishIpa, randomUdid, uid } from './helpers';

// Safari on an iPhone 17 Pro, as far as a page can tell. The iPhone 17 has the same screen.
const iphone = (browser: Browser) => browser.newPage({
  baseURL: FRONTEND, userAgent: 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.2 Mobile/15E148 Safari/604.1',
  viewport: { width: 402, height: 740 }, screen: { width: 402, height: 874 }, deviceScaleFactor: 3, hasTouch: true, isMobile: true,
});

async function approved(admin: APIRequestContext, email: string, models: Record<string, string>) {
  const user = await apiAs(email);
  const ids: Record<string, number> = {};
  for (const [name, model] of Object.entries(models)) {
    ids[name] = await enrollDevice(user, admin, randomUdid(), name, model);
    expect((await admin.post(`/api/admin/devices/${ids[name]}/approve`)).status()).toBe(202);
  }
  return { user, ids };
}

test('the web store finds out which device it is on', async ({ browser }, info) => {
  const run = uid();
  const admin = await apiAs(`admin-${run}@example.com`, true);
  const version = `2.${Date.now()}`;
  const appId = await publishIpa(admin, makeTestIpa(info.outputPath('ipa'), version), `Test-${version}.ipa`);

  await test.step('by its screen', async () => {
    const email = `screen-${run}@example.com`;
    await approved(admin, email, { 'My 17 Pro': 'iPhone18,1', 'My 16': 'iPhone17,3', 'My iPad': 'iPad13,4' });
    const page = await iphone(browser);
    await loginPage(page, email);
    await page.goto(`/install/${appId}`);
    await expect(page.getByText('This device: My 17 Pro')).toBeVisible();
    await page.goto('/register');
    await expect(page.locator('.item', { hasText: 'My 17 Pro' }).getByText('This device')).toBeVisible();
    await page.screenshot({ path: info.outputPath('my-devices.png') });
    await page.close();
  });

  await test.step('from the install, when two have the same screen', async () => {
    const email = `same-${run}@example.com`;
    const { user } = await approved(admin, email, { 'Work 17 Pro': 'iPhone18,1', 'Own 17': 'iPhone18,3' });
    const page = await iphone(browser);
    await loginPage(page, email);
    await page.goto(`/install/${appId}`);
    await expect(page.getByLabel('Which device is this?')).toBeVisible();
    const response = page.waitForResponse((r) => r.url().endsWith('/install-link'));
    await page.getByRole('button', { name: 'Install Test App' }).click();
    const url = new URL((await (await response).json()).manifest_url);
    // what iOS does next, naming its model
    await user.get(url.pathname + url.search, { headers: { 'User-Agent': 'com.apple.appstored/1.0 iOS/26.2 model/iPhone18,3 hwp/t8150' } });
    await expect(page.getByText('This device: Own 17')).toBeVisible({ timeout: 15_000 });
    await page.screenshot({ path: info.outputPath('install.png') });
    await page.reload();
    await expect(page.getByText('This device: Own 17')).toBeVisible();
    await page.getByRole('button', { name: 'Change' }).click();
    await page.getByLabel('Which device is this?').selectOption({ label: await page.locator('option', { hasText: 'Work 17 Pro' }).innerText() });
    await expect(page.getByText('This device: Work 17 Pro')).toBeVisible();
    await page.close();
  });

  await test.step('from the address enrollment and the app use', async () => {
    const email = `link-${run}@example.com`;
    const { ids } = await approved(admin, email, { A: 'iPhone18,1', B: 'iPhone18,1' });
    const page = await iphone(browser);
    await loginPage(page, email);
    await page.goto(`/register?status=linked&device=${ids.B}`);
    await expect(page).toHaveURL(/\/register\?status=linked$/);
    await expect(page.getByText('This device: B')).toBeVisible();
    await page.close();
  });
});
