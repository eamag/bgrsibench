import { dev } from '$app/env';
import type { Candidate } from './gameTypes';
import { countBlots, getPipCount } from './boardUtils';

export type Opponent = {
  id: string;
  name: string;
  url?: string;
  /** Arena submission WASM (leaderboard ABI), served from static/. */
  arena?: string;
};

export const wildbg = { id: 'wildbg', name: 'WildBG' };
export const builtins: Opponent[] = [
  wildbg,
  { id: 'racer', name: 'Racer' },
  { id: 'mistral', name: 'Mistral 5 Flash', arena: '/play/bots/mistral/backgammon.wasm' },
  { id: 'pvp', name: '2 players' }
];

export async function localOpponents(): Promise<Opponent[]> {
  if (!dev) return [];
  const ports = [
    { id: 'helium', name: 'Gemini Helium', url: '/_local/bots/backgammon_helium.wasm' },
    { id: 'sonnet', name: 'Claude Sonnet 5.5', url: '/_local/bots/backgammon_sonnet.wasm' }
  ];
  const found = await Promise.all(
    ports.map(async ({ url }) => {
      try {
        const res = await fetch(url, { method: 'HEAD', cache: 'no-store' });
        return res.status === 200 && res.headers.get('X-Bot-Local') === 'available';
      } catch {
        return false;
      }
    })
  );
  return ports.filter((_, i) => found[i]);
}

// A casual opponent. Prefer a pip lead and avoid leaving lone checkers.
function raceValue({ position }: Candidate) {
  return getPipCount(position, 'bot') - getPipCount(position, 'human') - 2 * countBlots(position);
}

export function createPlayer(bot: Opponent) {
  let worker: Worker | undefined;
  let cancel: (() => void) | undefined;
  function destroy() {
    cancel?.();
    worker?.terminate();
    worker = undefined;
  }
  return {
    destroy,
    async choose(moves: Candidate[]): Promise<Candidate> {
      if (!moves.length) throw new Error('WildBG returned no plays.');
      if (moves.length === 1 || bot.id === 'wildbg') return moves[0];
      // Never use WildBG's ranking to break ties for a different policy.
      const options = [...moves].sort((a, b) => {
        for (let i = 0; i < 26; i++) {
          const d = a.position[i] - b.position[i];
          if (d) return d;
        }
        return 0;
      });
      if (bot.id === 'racer') {
        return options.reduce((a, b) => (raceValue(b) > raceValue(a) ? b : a));
      }
      if (!dev || !bot.url) throw new Error('Opponent unavailable.');
      worker ??= new Worker(new URL('./policy.worker.ts', import.meta.url), { type: 'module' });
      const active = worker;
      return new Promise((resolve, reject) => {
        const fail = () => {
          clearTimeout(timer);
          cancel = undefined;
          destroy();
          reject(
            new Error(`${bot.name} could not play. Start a new game to retry or switch opponents.`)
          );
        };
        const timer = setTimeout(fail, 10000);
        cancel = fail;
        active.onmessage = ({ data: index }) => {
          if (!Number.isInteger(index) || !options[index]) return fail();
          clearTimeout(timer);
          cancel = undefined;
          resolve(options[index]);
        };
        active.onerror = active.onmessageerror = fail;
        active.postMessage({ url: bot.url, positions: options.map((m) => m.position) });
      });
    }
  };
}
