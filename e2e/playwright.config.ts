import { defineConfig, devices } from '@playwright/test';

// No screen in these, so one project is enough.
const SERVER_ONLY = /09-ownership|09-old-name/;

export default defineConfig({
  testDir: './tests',
  globalSetup: './global-setup.ts',
  timeout: 60_000,
  expect: { timeout: 15_000 },
  // Only for the machine's network changing under the browser (lib/test.ts), which on a busy machine can happen twice
  // to one spec: any other failure on a retry fails at once, so a flake can't hide behind it.
  retries: 2,
  fullyParallel: false, // a spec file's tests share its container, in order
  workers: process.env.E2E_WORKERS ? Number(process.env.E2E_WORKERS) : process.env.CI ? 2 : 4,
  forbidOnly: !!process.env.CI,
  reporter: [['list'], ['html', { open: 'never' }]],
  use: {
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    actionTimeout: 15_000,
    navigationTimeout: 30_000,
  },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'], viewport: { width: 1280, height: 800 } } },
    { name: 'android', testIgnore: SERVER_ONLY, use: { ...devices['Pixel 7'] } },
    { name: 'iphone', testIgnore: SERVER_ONLY, use: { ...devices['iPhone 14'] } },
  ],
});
