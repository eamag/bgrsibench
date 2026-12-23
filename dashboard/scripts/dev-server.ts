import { readFileSync, readdirSync, existsSync } from 'node:fs';
import { resolve } from 'node:path';

// Reuse this checkout's loopback Vite server. Leave stale records, other
// commands and different checkouts to Vite's own lock handling.
export function runningDashboard() {
  const locks = resolve('node_modules/.vite/lock');
  if (!existsSync(locks)) return;
  for (const file of readdirSync(locks)) {
    if (!file.endsWith('.json')) continue;
    try {
      const lock = JSON.parse(readFileSync(resolve(locks, file), 'utf8'));
      if (lock.command !== 'dev' || lock.root !== process.cwd() || !(lock.pid > 0)) continue;
      process.kill(lock.pid, 0);
      const url = lock.urls.local.find((s: string) => /^http:\/\/127\.0\.0\.1:\d+\/$/.test(s));
      if (url) return String(url);
    } catch {
      // A process can exit or release the lock between listing and reading it.
    }
  }
}
