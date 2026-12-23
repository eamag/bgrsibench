import { defineConfig } from '@playwright/test';
import { runningDashboard } from './scripts/dev-server.ts';

const practice = process.env.PRACTICE === '1';
const port = practice ? 5187 : 8793;
const live = practice ? runningDashboard() : undefined;
const baseURL = live ? new URL(live).origin : 'http://127.0.0.1:' + port;

export default defineConfig({
  testDir: './tests',
  testMatch: practice ? 'practice.ts' : 'browser.ts',
  workers: 2,
  reporter: 'list',
  use: { baseURL, trace: practice ? 'off' : 'retain-on-failure' },
  projects: [
    { name: 'desktop', use: { browserName: 'chromium', viewport: { width: 1366, height: 900 } } },
    {
      name: 'mobile',
      grepInvert: /@audit/,
      use: {
        browserName: 'webkit',
        viewport: { width: 390, height: 844 },
        isMobile: true,
        hasTouch: true
      }
    },
    ...(practice
      ? []
      : [
          {
            name: 'tablet',
            grepInvert: /@audit/,
            use: { browserName: 'firefox' as const, viewport: { width: 800, height: 1024 } }
          }
        ])
  ],
  webServer: {
    command: practice
      ? 'bun run dev --port ' + port + ' --strictPort'
      : 'bunx wrangler dev --local --ip 127.0.0.1 --port ' +
        port +
        ' --inspector-port 0 --log-level error',
    url: baseURL,
    reuseExistingServer: !!live,
    env: { WRANGLER_SEND_METRICS: 'false' }
  }
});
