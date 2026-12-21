import { defineConfig, devices } from '@playwright/test';
import { BACKEND, FRONTEND } from './env';

// The frontend is built and served by `vite preview`, which reuses the dev proxy in frontend/vite.config.ts
// (/api, /auth, /register/profile, /register/udid, /manifest, /ipas -> http://localhost:8000).
const CI = !!process.env.CI;

export default defineConfig({
  testDir: './tests',
  // One backend and one SQLite database: run serially so tests never race on shared state.
  workers: 1,
  fullyParallel: false,
  forbidOnly: CI,
  retries: CI ? 1 : 0,
  timeout: 30_000,
  expect: { timeout: 10_000 },
  reporter: CI ? [['list'], ['html', { open: 'never' }]] : [['list']],
  use: { baseURL: FRONTEND, trace: 'retain-on-failure', screenshot: 'only-on-failure' },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: [
    {
      command: 'bash ./start-backend.sh',
      url: `${BACKEND}/healthz`,
      reuseExistingServer: false,
      timeout: 60_000,
    },
    {
      // vite build only: type-checking is the frontend CI job's work.
      command: 'npx vite build && npx vite preview --host 127.0.0.1 --port 4173 --strictPort',
      cwd: '../frontend',
      url: FRONTEND,
      reuseExistingServer: false,
      timeout: 120_000,
    },
  ],
});
