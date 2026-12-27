import { records, gameNames } from './data.ts';
import { combinedScores, cohortOrder, slug, type Bounds } from './combined.ts';
import type { PendingRow, RecordRow } from '../../scripts/data.ts';
import pendingRows from './generated/pending.json';
import games from './generated/games.json';
import type { GameInfo } from '../../scripts/guides.ts';

export const pending = pendingRows as PendingRow[];

export const effort = 'sonnet_effort_20261217';
export const combined = combinedScores(records);
export const setups = combinedScores(records, true);
const peer = records;
export const hasEffort = peer.some((r) => r.cohort === effort);
export const effortLink = scoreLink('rs_harmonies', effort);

// Cohort IDs are the only date metadata retained by the public export. Do not
// substitute the pilot's lastRecord: it describes an older, smaller field.
export function cohortDate(id: string): string | null {
  const match = id.match(/(?:^|[^0-9])(20\d{2})[-_]?(\d{2})[-_]?(\d{2})(?:[^0-9]|$)/);
  if (!match) return null;
  const [year, month, day] = match.slice(1).map(Number);
  const date = new Date(Date.UTC(year, month - 1, day));
  if (
    date.getUTCFullYear() !== year ||
    date.getUTCMonth() !== month - 1 ||
    date.getUTCDate() !== day
  )
    return null;
  return date.toISOString().slice(0, 10);
}

const datedPeerCohorts = [...new Set(peer.map((r) => r.cohort))].flatMap((id) => {
  const date = cohortDate(id);
  return date ? [{ id, date }] : [];
});
export const latestPeerCohort =
  datedPeerCohorts.sort(
    (a, b) => b.date.localeCompare(a.date) || cohortOrder(a.id) - cohortOrder(b.id)
  )[0] ?? null;
export const latestPeerDate = latestPeerCohort
  ? new Intl.DateTimeFormat('en-GB', {
      day: 'numeric',
      month: 'short',
      year: 'numeric',
      timeZone: 'UTC'
    }).format(new Date(latestPeerCohort.date + 'T00:00:00Z'))
  : null;

export function scoreLink(game: string, cohort: string) {
  const params = new URLSearchParams({ cohort });
  return '/games/' + game + '?' + params + '#results';
}

export function setupSlug(r: { model: string; configuration: string }) {
  return slug(r.model + ' ' + r.configuration);
}

export function bounds(r: { score_95_low: string; score_95_high: string }): Bounds {
  return [+r.score_95_low, +r.score_95_high];
}

export function standingsFor(rows: RecordRow[]) {
  const sorted = rows
    .map((row) => ({
      ...row,
      pct: (100 * +row.points) / +row.games,
      interval: bounds(row),
      slug: setupSlug(row)
    }))
    .sort((a, b) => b.pct - a.pct || a.slug.localeCompare(b.slug, 'en'));
  return sorted.map((r) => ({
    ...r,
    place: 1 + sorted.filter((s) => s.pct > r.pct + 1e-9).length,
    tied: sorted.filter((s) => Math.abs(s.pct - r.pct) <= 1e-9).length > 1
  }));
}

// Show only cohorts used in the leaderboard (plus Sonnet's thinking-level sweep
// linked directly from its row), hiding superseded interim/preview/replay runs.
const publicCohorts = new Map<string, Set<string>>();
for (const model of combined.models) {
  for (const game of model.games) {
    let set = publicCohorts.get(game.game);
    if (!set) publicCohorts.set(game.game, (set = new Set()));
    set.add(game.cohort);
  }
}
if (hasEffort) {
  let set = publicCohorts.get('rs_harmonies');
  if (!set) publicCohorts.set('rs_harmonies', (set = new Set()));
  set.add(effort);
}

// Games in the current catalog. Other ids in the results are retired rulesets.
export const currentGames = games as GameInfo[];

// A current game keeps its page before its first results.
const titles = new Map(gameNames(peer));
for (const p of pending) if (!titles.has(p.id)) titles.set(p.id, p.game);
for (const g of currentGames) if (!titles.has(g.id)) titles.set(g.id, g.title);
export const catalog = [...titles]
  .sort((a, b) => a[1].localeCompare(b[1], 'en'))
  .map(([id, title]) => {
    const rows = peer.filter((r) => r.game_id === id);
    const visible = publicCohorts.get(id) ?? new Set<string>();
    const scoreSets = [...new Set(rows.map((r) => r.cohort))]
      .filter((cohort) => visible.has(cohort))
      .map((cohort) => {
        const field = standingsFor(rows.filter((r) => r.cohort === cohort));
        const matches = field.reduce((sum, row) => sum + Number(row.games), 0) / 2;
        return { cohort, field, matches, metric: field[0].score_metric, combined: false };
      });
    // Prefer the widest field. Exact links from a model keep its selected cohort.
    scoreSets.sort(
      (a, b) => b.field.length - a.field.length || cohortOrder(a.cohort) - cohortOrder(b.cohort)
    );
    // Unified table: each model keeps its highest-preference cohort for this game.
    const bestCohort = new Map<string, number>();
    for (const r of rows) {
      const rank = cohortOrder(r.cohort);
      const prev = bestCohort.get(r.model);
      if (prev === undefined || rank < prev) bestCohort.set(r.model, rank);
    }
    const canonicalRows = rows.filter((r) => cohortOrder(r.cohort) === bestCohort.get(r.model));
    const canonical = {
      cohort: '',
      field: standingsFor(canonicalRows),
      matches: 0,
      metric: canonicalRows[0]?.score_metric ?? '',
      combined: true
    };
    return { id, title, canonical, scoreSets };
  });
export type ScoreSet = (typeof catalog)[number]['scoreSets'][number];

export function practiceFor(id: string) {
  const links: Record<string, { href: string; label: string; note?: string }> = {
    backgammon: { href: '/play/backgammon', label: 'Play Backgammon' },
    rs_harmonies: { href: '/play/harmonies', label: 'Play Harmonies' },
    poker: {
      href: '/play/poker',
      label: 'Play Poker',
      note: 'Practice is against Claude Sonnet 5.6’s bot, rebuilt to run in your browser.'
    },
    rs_dune_native: {
      href: '/play/dune',
      label: 'Play Dune',
      note: 'Practice is against Mistral 5 Flash in your browser, on the current Rust benchmark ruleset.'
    },
    rs_dune_imperium: {
      href: '/play/dune',
      label: 'Play Dune',
      note: 'Practice uses the current Rust engine; these scores use the historical WASM ruleset.'
    }
  };
  return links[id] ?? null;
}

// Show narrow opponent coverage next to the aggregate, using only scored games.
export function soleOpponent(model: (typeof combined.models)[number]) {
  const names = new Set<string>();
  for (const game of model.games) {
    const field = peer.filter((r) => r.game_id === game.game && r.cohort === game.cohort);
    if (field.length !== 2) return null;
    const opponent = field.find((r) => r.model !== model.name);
    if (!opponent) return null;
    names.add(opponent.model);
  }
  return names.size === 1 ? [...names][0] : null;
}
