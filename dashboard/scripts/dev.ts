import { $ } from 'bun';
import { runningDashboard } from './dev-server.ts';

const args = Bun.argv.slice(2);
const live = args.length ? undefined : runningDashboard();
const response = live
  ? await fetch(live + '@vite/client', {
      redirect: 'error',
      signal: AbortSignal.timeout(1500)
    }).catch(() => null)
  : null;

if (response?.ok) {
  await response.body?.cancel();
  console.log('Dashboard already running at ' + live);
} else {
  await $`bun run data`;
  await $`vite dev --host 127.0.0.1 ${args}`;
}
