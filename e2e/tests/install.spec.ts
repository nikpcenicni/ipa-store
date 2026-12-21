import { expect, test } from '@playwright/test';
import { apiAs, enrollDevice, loginPage, makeTestIpa, publishIpa, randomUdid, uid } from './helpers';

test('a published app reaches a user with an approved device, with an itms-services install link', async ({ page }, info) => {
  const run = uid();
  // A fresh version each run: the test IPA always has the same bundle id and name ("Test App").
  const version = `1.${Date.now()}`;
  const admin = await apiAs(`admin-${run}@example.com`, true);
  const email = `installer-${run}@example.com`;
  const user = await apiAs(email);

  const appId = await publishIpa(admin, makeTestIpa(info.outputPath('ipa'), version), `Test-${version}.ipa`);
  const udid = randomUdid();
  const devId = await enrollDevice(user, admin, udid, `Installer ${run}`);
  const ok = await admin.post(`/api/admin/devices/${devId}/approve`);
  expect(ok.status()).toBe(202);

  await loginPage(page, email);
  const card = page.getByRole('main').getByRole('link', { name: /^Test App/ });
  await expect(card).toBeVisible();
  await card.click();
  await expect(page).toHaveURL(new RegExp(`/install/${appId}$`));
  await expect(page.getByRole('heading', { level: 1, name: 'Test App' })).toBeVisible();
  await expect(page.getByText(version, { exact: true })).toBeVisible();

  // Install asks the API for a short-lived link and sends Safari to itms-services://, which Chromium cannot
  // open; check the link the page received instead.
  const linkResp = page.waitForResponse((r) => r.url().endsWith(`/api/apps/${appId}/install-link`) && r.request().method() === 'POST');
  await page.getByRole('button', { name: 'Install Test App' }).click();
  const link = await (await linkResp).json();
  expect(link.itms_url).toMatch(/^itms-services:\/\/\?action=download-manifest&url=/);
  const manifestUrl = decodeURIComponent(link.itms_url.split('&url=')[1]);
  expect(manifestUrl).toBe(link.manifest_url);
  expect(manifestUrl).toMatch(new RegExp(`/manifest/${appId}\\.plist\\?t=`));

  // The manifest the link points at is served (through the same proxy) and names the IPA.
  const manifest = await user.get(new URL(manifestUrl).pathname + new URL(manifestUrl).search);
  expect(manifest.status()).toBe(200);
  expect(await manifest.text()).toContain('software-package');
  await admin.dispose();
  await user.dispose();
});
