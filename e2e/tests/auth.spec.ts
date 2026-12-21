import { expect, test } from '@playwright/test';
import { loginPage, uid } from './helpers';

test('an unauthenticated visitor is sent to the login', async ({ page }) => {
  // OIDC is not configured in the test stack, so /auth/login itself answers 503; the redirect is what matters.
  await page.goto('/apps');
  await page.waitForURL(/\/auth\/login\?next=%2Fapps/);
});

test('a regular user sees Apps and My devices but not the admin area', async ({ page }) => {
  await loginPage(page, `user-${uid()}@example.com`);
  const nav = page.getByRole('navigation', { name: 'Main' });
  await expect(nav.getByRole('link', { name: 'Apps' })).toBeVisible();
  await expect(nav.getByRole('link', { name: 'My devices' })).toBeVisible();
  for (const admin of ['People', 'Devices', 'Sources', 'Reports', 'Jobs']) {
    await expect(nav.getByRole('link', { name: new RegExp(`^${admin}`) })).toHaveCount(0);
  }

  await nav.getByRole('link', { name: 'My devices' }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'My devices' })).toBeVisible();
  await expect(page.getByText('No devices registered yet.')).toBeVisible();

  // Typing an admin URL shows the not-authorized notice instead of admin data.
  await page.goto('/admin/devices');
  await expect(page.getByText('This page is for administrators only.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Approve', exact: true })).toHaveCount(0);
});
