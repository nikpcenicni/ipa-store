import { expect, test } from '@playwright/test';
import { apiAs, enrollDevice, loginPage, randomUdid, uid } from './helpers';

test('admin approves a pending device and gets the portal and re-sign guidance', async ({ page }) => {
  const run = uid();
  const udid = randomUdid();
  const name = `E2E Phone ${run}`;
  const admin = await apiAs(`admin-${run}@example.com`, true);
  const user = await apiAs(`owner-${run}@example.com`);
  await enrollDevice(user, admin, udid, name);

  await loginPage(page, `admin-${run}@example.com`, true);
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: /^Devices/ }).click();
  const main = page.getByRole('main');
  await expect(main.getByRole('heading', { level: 1, name: 'Devices' })).toBeVisible();

  // Narrow the list to this device so the row's buttons are unambiguous.
  await main.getByRole('searchbox', { name: 'Search devices' }).fill(udid);
  await expect(main.getByText(udid)).toBeVisible();
  await expect(main.getByText(name)).toBeVisible();
  await expect(main.getByText('Not verified')).toBeVisible();  // the fake answer has no signature
  await expect(main.getByText('pending', { exact: true }).filter({ visible: true })).toBeVisible();

  await main.getByRole('button', { name: 'Approve', exact: true }).click();

  await expect(main.getByRole('status')).toContainText(`Approved ${name}.`);
  await expect(main.getByText('approved', { exact: true }).filter({ visible: true })).toBeVisible();
  await expect(main.getByRole('button', { name: 'Approve', exact: true })).toHaveCount(0);
  // Manual mode (no App Store Connect automation): the next steps in the Apple Developer Portal.
  await expect(main.getByText(/download the Apple import file, import it in the Apple Developer Portal/)).toBeVisible();
  await expect(main.getByText('Re-sign all apps')).toBeVisible();

  // The owner sees the new status on My devices.
  const mine = await (await user.get('/api/devices/mine')).json();
  expect(mine.find((d: { udid: string }) => d.udid.toUpperCase() === udid)?.status).toBe('approved');
  await admin.dispose();
  await user.dispose();
});
