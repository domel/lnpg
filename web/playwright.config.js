import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './tests',
  timeout: 120_000,
  use: {
    baseURL: 'http://127.0.0.1:8179',
    launchOptions: { executablePath: process.env.LNPG_CHROMIUM },
  },
  webServer: {
    command: 'python3 -m http.server 8179 --bind 127.0.0.1 --directory dist',
    url: 'http://127.0.0.1:8179',
  },
});
