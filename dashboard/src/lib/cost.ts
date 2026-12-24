import { slug } from './combined.ts';

export type CostRow = {
  game_id: string;
  model: string;
  configuration: string;
  builds: number;
  cost: number;
  score: number;
  // The builds have no token record, so the price comes from their duration.
  estimated: boolean;
};
export type CostPoint = {
  key: string;
  model: string;
  configuration: string;
  href: string;
  builds: number;
  games: number;
  cost: number;
  score: number;
  estimated: boolean;
  best: boolean;
};

// The leaderboard ranks models from two games up, so the chart does too.
export const minGames = 2;

const mean = (values: number[]) => values.reduce((sum, v) => sum + v, 0) / values.length;

// The Pareto frontier: setups that no other setup beats on both price and score.
export function frontier<T extends { cost: number; score: number }>(points: readonly T[]) {
  let best = -Infinity;
  return [...points]
    .sort((a, b) => a.cost - b.cost || b.score - a.score)
    .filter((p) => p.score > best && ((best = p.score), true));
}

// One point per setup, for one game or averaged over games with equal weight.
export function costPoints(rows: readonly CostRow[], game: string | null): CostPoint[] {
  const setups = new Map<string, CostRow[]>();
  for (const row of rows) {
    if (game && row.game_id !== game) continue;
    const key = slug(row.model + ' ' + row.configuration);
    setups.set(key, [...(setups.get(key) ?? []), row]);
  }
  const points = [...setups]
    .filter(([, group]) => game || group.length >= minGames)
    .map(([key, group]) => ({
      key,
      model: group[0].model,
      configuration: group[0].configuration,
      href: '/models/' + slug(group[0].model),
      builds: group.reduce((sum, r) => sum + r.builds, 0),
      games: group.length,
      cost: mean(group.map((r) => r.cost)),
      score: mean(group.map((r) => r.score)),
      estimated: group.some((r) => r.estimated)
    }));
  const best = new Set(frontier(points).map((p) => p.key));
  return points
    .map((p) => ({ ...p, best: best.has(p.key) }))
    .sort((a, b) => a.cost - b.cost || b.score - a.score);
}

export function dollars(value: number) {
  return '$' + value.toFixed(value < 0.01 ? 3 : 2);
}
