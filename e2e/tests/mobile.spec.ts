import { expect, test } from '@playwright/test';
import { apiAs, enrollDevice, loginPage, overflowsHorizontally, randomUdid, uid } from './helpers';

// iPhone 12-15 size. The project is Chromium, so emulate the phone rather than use the WebKit device preset.
test.use({
  viewport: { width: 390, height: 844 },
  deviceScaleFactor: 3,
  isMobile: true,
  hasTouch: true,
  userAgent: 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.2 Mobile/15E148 Safari/604.1',
});

test('phone: Apps and My devices do not scroll sideways', async ({ page }) => {
  const run = uid();
  const email = `phone-${run}@example.com`;
  // A device with a long UDID and name, the widest thing on My devices.
  const admin = await apiAs(`admin-${run}@example.com`, true);
  const user = await apiAs(email);
  await enrollDevice(user, admin, randomUdid(), `A rather long device name ${run}`);

  await loginPage(page, email);
  await expect(page.getByRole('main').getByRole('heading', { level: 1, name: 'Apps' })).toBeVisible();
  expect(await overflowsHorizontally(page), 'Apps overflows horizontally').toBe(false);

  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'My devices' }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'My devices' })).toBeVisible();
  await expect(page.getByText(`A rather long device name ${run}`)).toBeVisible();
  expect(await overflowsHorizontally(page), 'My devices overflows horizontally').toBe(false);
  await admin.dispose();
  await user.dispose();
});

test('phone: admin menu opens and the Devices page fits', async ({ page }) => {
  await loginPage(page, `phone-admin-${uid()}@example.com`, true);
  await page.getByRole('button', { name: /^Open menu/ }).click();
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: /^Devices/ }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'Devices' })).toBeVisible();
  expect(await overflowsHorizontally(page), 'Admin Devices overflows horizontally').toBe(false);
});
