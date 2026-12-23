import { cohortPreference } from './generated/cohorts.ts';

export { cohortPreference };

type RowLike = Readonly<Record<string, string>>;

// One set of scores per (game, model): the first cohort in
// cohortPreference (data/cohorts.toml, generated into
// ./generated/cohorts.ts) that has a peer record for the pair wins, so
// replay snapshots of the same scores never double-count. Rows from
// several configurations of that model in the chosen cohort are pooled
// by points. A model's combined score is the mean peer-points share
// across its canonical games. Opponent pools and budgets differ between
// cohorts; the games-covered count beside each score is part of the result.

const preference = new Map<string, number>(cohortPreference.map((c, i) => [c, i]));

export function cohortOrder(cohort: string) {
  const rank = preference.get(cohort);
  if (rank === undefined) throw new Error('Unknown peer scoring cohort: ' + cohort);
  return rank;
}

// Student-t critical values for independent game titles. The table covers
// the full game registry. Generated with scipy.stats.t.ppf(.975, df), df=1..67.
const t975 = [
  12.70620474, 4.30265273, 3.18244631, 2.77644511, 2.57058184, 2.44691185, 2.36462425, 2.30600414,
  2.26215716, 2.22813885, 2.20098516, 2.17881283, 2.16036866, 2.14478669, 2.13144955, 2.1199053,
  2.10981558, 2.10092204, 2.09302405, 2.08596345, 2.07961384, 2.07387307, 2.06865761, 2.06389856,
  2.05953855, 2.05552944, 2.05183052, 2.04840714, 2.04522964, 2.04227246, 2.03951345, 2.03693334,
  2.0345153, 2.03224451, 2.03010793, 2.028094, 2.02619246, 2.02439416, 2.02269092, 2.02107539,
  2.01954097, 2.0180817, 2.0166922, 2.01536757, 2.01410339, 2.0128956, 2.01174051, 2.01063476,
  2.00957524, 2.00855911, 2.00758377, 2.00664681, 2.005746, 2.00487929, 2.00404478, 2.00324072,
  2.00246546, 2.00171748, 2.00099538, 2.00029782, 1.99962358, 1.99897152, 1.99834054, 1.99772965,
  1.99713791, 1.99656442, 1.99600835
];

export type Bounds = readonly [number, number];

export function gameInterval(scores: readonly number[]): Bounds | null {
  const n = scores.length;
  if (n < 2) return null;
  const critical = t975[n - 2];
  if (!critical) throw new Error('Extend the game interval table for ' + n + ' games');
  const mean = scores.reduce((sum, value) => sum + value, 0) / n;
  const sumSquares = scores.reduce((sum, value) => sum + (value - mean) ** 2, 0);
  const radius = critical * Math.sqrt(sumSquares / (n * (n - 1)));
  return [Math.max(0, mean - radius), Math.min(100, mean + radius)];
}

export function slug(name: string) {
  return name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '');
}

type GameScore = {
  game: string;
  name: string;
  cohort: string;
  pct: number;
  matches: number;
  points: number;
  setups: string[];
};

export function combinedScores(rows: readonly RowLike[], bySetup = false) {
  const field = new Map<
    string,
    {
      name: string;
      configuration: string;
      configurations: Set<string>;
      records: number;
      scoreSets: Map<string, RowLike[]>;
    }
  >();
  const titles = new Set<string>();
  for (const row of rows) {
    if (!row.model || row.model === 'Built-in bots') continue;
    const configuration = bySetup ? row.configuration : '';
    const key = JSON.stringify([row.model, configuration]);
    const entry = field.get(key) ?? {
      name: row.model,
      configuration,
      configurations: new Set<string>(),
      records: 0,
      scoreSets: new Map<string, RowLike[]>()
    };
    entry.records++;
    if (row.configuration) entry.configurations.add(row.configuration);
    field.set(key, entry);
    if (row.result !== 'Peer scores') continue;
    const rank = cohortOrder(row.cohort);
    if (
      !row.game_id ||
      !row.score_pct?.trim() ||
      !row.points?.trim() ||
      !Number.isInteger(+row.games) ||
      +row.games <= 0 ||
      !Number.isFinite(+row.points) ||
      +row.points < 0 ||
      +row.points > +row.games ||
      !Number.isFinite(+row.score_pct)
    )
      throw new Error('Invalid peer record in ' + row.cohort + '/' + row.model);
    titles.add(row.game_id);
    const held = entry.scoreSets.get(row.game_id);
    if (!held || rank < cohortOrder(held[0].cohort)) entry.scoreSets.set(row.game_id, [row]);
    else if (rank === cohortOrder(held[0].cohort)) held.push(row);
  }

  const models = [...field.values()].map(
    ({ name, configuration, configurations, records, scoreSets }) => {
      const games: GameScore[] = [...scoreSets.entries()]
        .map(([game, picked]) => {
          const points = picked.reduce((sum, r) => sum + Number(r.points), 0);
          const matches = picked.reduce((sum, r) => sum + Number(r.games), 0);
          return {
            game,
            name: picked[0].game,
            pct: (100 * points) / matches,
            cohort: picked[0].cohort,
            matches,
            points,
            setups: picked.map((r) => r.configuration).sort()
          };
        })
        .sort((a, b) => a.name.localeCompare(b.name, 'en') || a.game.localeCompare(b.game, 'en'));
      const scores = games.map((g) => g.pct);
      return {
        name,
        configuration,
        records,
        slug: slug(name + ' ' + configuration),
        configurations: [...configurations].sort((a, b) => a.localeCompare(b, 'en')),
        games,
        score: games.length ? scores.reduce((sum, s) => sum + s, 0) / games.length : null,
        interval: gameInterval(scores)
      };
    }
  );
  // A single title can have a per-game interval but no between-game variance.
  // Retain the observation and keep it out of the cross-game ranks.
  const ranked = models.filter((m) => m.interval);
  const entries = models
    .map((m) => ({
      ...m,
      place: m.interval ? 1 + ranked.filter((r) => r.score! > m.score! + 1e-9).length : null,
      tied: !!m.interval && ranked.filter((r) => Math.abs(r.score! - m.score!) <= 1e-9).length > 1
    }))
    .sort(
      (a, b) =>
        Number(!a.place) - Number(!b.place) ||
        (b.score ?? -1) - (a.score ?? -1) ||
        a.slug.localeCompare(b.slug, 'en')
    );
  return { models: entries, games: titles.size };
}

export type CombinedModel = ReturnType<typeof combinedScores>['models'][number];
