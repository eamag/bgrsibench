import { createHash } from 'node:crypto';
import { playTurn } from './nard.ts';
import { cohortPreference } from '../src/lib/generated/cohorts.ts';
import { expect, test, type Page } from '@playwright/test';
import { AxeBuilder } from '@axe-core/playwright';
import { readdirSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';

const starterGames = JSON.parse(
  readFileSync(new URL('../src/lib/generated/challenge.json', import.meta.url), 'utf8')
) as Array<{ key: string; moveMs: number; play: boolean; id: string; bgg: string }>;
// A current game is listed under its catalog title, a retired ruleset under the title in the results.
const currentGames = JSON.parse(
  readFileSync(new URL('../src/lib/generated/games.json', import.meta.url), 'utf8')
) as Array<{ id: string; title: string }>;

// Expected counts come from the published rows, so a rescore does not break these tests.
const archive = JSON.parse(
  readFileSync(new URL('../src/lib/generated/results.json', import.meta.url), 'utf8')
) as { columns: string[]; rows: string[][] };
const records = archive.rows.map((row) =>
  Object.fromEntries(archive.columns.map((key, i) => [key, row[i]]))
);
const preference = (cohort: string) => cohortPreference.indexOf(cohort);
// A game's table shows each model's rows from its highest-preference cohort.
function tableRows(game: string) {
  const rows = records.filter((r) => r.game_id === game);
  return rows.filter((r) =>
    rows.every((o) => o.model !== r.model || preference(o.cohort) >= preference(r.cohort))
  ).length;
}
// The games of the newest dated cohort, which `/games?latest=1` lists.
function latestGames() {
  const date = (id: string) => id.match(/20\d\d-?\d\d-?\d\d/)?.[0].replaceAll('-', '') ?? '';
  const [latest] = [...new Set(records.map((r) => r.cohort))].sort(
    (a, b) => date(b).localeCompare(date(a)) || preference(a) - preference(b)
  );
  const shown = new Map(records.filter((r) => r.cohort === latest).map((r) => [r.game_id, r.game]));
  for (const g of currentGames) if (shown.has(g.id)) shown.set(g.id, g.title);
  return [...shown.values()];
}

const errors = new WeakMap<Page, string[]>();
test.beforeEach(async ({ page, baseURL }) => {
  const issues: string[] = [];
  errors.set(page, issues);
  page.on('pageerror', (err) => issues.push(err.message));
  page.on('console', (msg) => {
    if (msg.type() === 'error' || /deprecated|hydration_mismatch/.test(msg.text()))
      issues.push(msg.text());
  });
  page.on('request', (req) => {
    if (/^https?:/.test(req.url()) && new URL(req.url()).origin !== baseURL)
      issues.push('Third-party request ' + req.url());
  });
});
test.afterEach(async ({ page }) => expect(errors.get(page)).toEqual([]));

async function open(page: Page, path: string) {
  const res = await page.goto(path);
  expect(res?.status()).toBe(200);
  await page.waitForLoadState('networkidle');
  await page.evaluate(() => document.fonts.ready);
}
async function fits(page: Page) {
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)
  ).toBeLessThanOrEqual(0);
}

type LeaderboardRow = {
  rank: string;
  place: number | null;
  name: string;
  href: string | null;
  score: number | null;
  interval: readonly [number, number] | null;
  singleGame: boolean;
  games: number;
};

async function leaderboardRows(page: Page, title: string): Promise<LeaderboardRow[]> {
  const table = page.getByRole('table', { name: title });
  // Rows with directions have no rank.
  const rows = table.locator('tbody tr:not(.companion)');
  const data: LeaderboardRow[] = [];
  for (let i = 0; i < (await rows.count()); i++) {
    const row = rows.nth(i);
    const strong = row.locator('.rating strong');
    const scoreText = (await strong.count()) ? await strong.first().textContent() : null;
    const bounds = row.locator('.bounds');
    const boundsText = (await bounds.count()) ? ((await bounds.first().textContent()) ?? '') : '';
    const match = boundsText.match(/(\d+(?:\.\d+)?)–(\d+(?:\.\d+)?)/);
    const gamesText = (await row.locator('.games').textContent()) ?? '';
    const rank = ((await row.locator('.rank').textContent()) ?? '').trim();
    data.push({
      rank,
      place: rank === '—' ? null : Number(rank.replace('=', '')),
      name: ((await row.locator('a.model').textContent()) ?? '').trim(),
      href: await row.locator('a.model').getAttribute('href'),
      score: scoreText === null ? null : Number(scoreText),
      interval: match ? ([Number(match[1]), Number(match[2])] as const) : null,
      singleGame: boundsText.includes('Single game'),
      games: Number(gamesText.match(/\d+/)?.[0] ?? 0)
    });
  }
  return data;
}

function expectRankedOrder(data: LeaderboardRow[]) {
  const ranked = data.filter((r) => r.place !== null);
  const unranked = data.filter((r) => r.place === null);
  expect(ranked.length).toBeGreaterThanOrEqual(1);
  expect(data.slice(0, ranked.length)).toEqual(ranked);
  expect(ranked[0].place).toBe(1);
  for (let i = 1; i < ranked.length; i++) {
    expect(ranked[i].place!).toBeGreaterThanOrEqual(ranked[i - 1].place!);
    // Scores display to one decimal, so allow one rounding step of slack.
    expect(ranked[i - 1].score! + 0.11).toBeGreaterThanOrEqual(ranked[i].score!);
  }
  for (let i = 1; i < unranked.length; i++) {
    expect((unranked[i - 1].score ?? -1) + 0.11).toBeGreaterThanOrEqual(unranked[i].score ?? -1);
  }
  for (const row of data) {
    if (row.score === null) {
      expect(row.games, row.name).toBe(0);
      continue;
    }
    expect(row.score, row.name).toBeGreaterThanOrEqual(0);
    expect(row.score, row.name).toBeLessThanOrEqual(100);
    expect(row.games, row.name).toBeGreaterThanOrEqual(1);
    if (row.place === null) {
      expect(row.games, row.name).toBe(1);
      expect(row.singleGame, row.name).toBe(true);
      expect(row.interval, row.name).toBeNull();
    } else {
      expect(row.interval, row.name).not.toBeNull();
      const [lo, hi] = row.interval!;
      expect(lo, row.name).toBeLessThanOrEqual(hi);
      expect(lo, row.name).toBeLessThanOrEqual(row.score + 0.11);
      expect(hi, row.name).toBeGreaterThanOrEqual(row.score - 0.11);
    }
  }
  return { ranked, unranked };
}

test('combined table sorts by score and has no alternate views', async ({ page }) => {
  await open(page, '/');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    /Can models build better game bots/
  );
  await expect(page.getByText('A speedrun for every game')).toBeVisible();
  const table = page.getByRole('table', { name: 'Model leaderboard' });
  const rows = table.locator('tbody tr');
  expect(await rows.count()).toBeGreaterThanOrEqual(11);
  const data = await leaderboardRows(page, 'Model leaderboard');
  expect(data.length).toBeGreaterThanOrEqual(11);
  const { ranked } = expectRankedOrder(data);
  const topScore = Math.max(...ranked.map((r) => r.score!));
  const lowScore = Math.min(...ranked.map((r) => r.score!));
  expect(data[0].score).toBe(topScore);
  await table.getByRole('button', { name: 'Combined score' }).click();
  const ascending = await leaderboardRows(page, 'Model leaderboard');
  const ascendingRanked = ascending.filter((r) => r.place !== null);
  expect(ascendingRanked[0].score).toBe(lowScore);
  expect(Math.max(...ascendingRanked.map((r) => r.place!))).toBe(ascendingRanked[0].place);
  // Ranked models stay ahead of the unranked block in both directions.
  expect(ascending.slice(0, ascendingRanked.length)).toEqual(ascendingRanked);
  await table.getByRole('button', { name: 'Combined score' }).click();
  await table.getByRole('button', { name: 'Model', exact: true }).click();
  const byName = await leaderboardRows(page, 'Model leaderboard');
  const names = byName.map((r) => r.name);
  expect(names).toEqual([...names].sort((a, b) => a.localeCompare(b, 'en')));
  await expect(page.getByRole('button', { name: 'Chart', exact: true })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Setups', exact: true })).toHaveCount(0);
});

test('rows with directions follow the score order and link to the explanation', async ({
  page
}) => {
  await open(page, '/');
  const table = page.getByRole('table', { name: 'Model leaderboard' });
  const rows = table.locator('tr.companion');
  await expect(rows).toHaveCount(2);
  for (const rank of await rows.locator('.rank').allTextContents()) expect(rank.trim()).toBe('—');
  for (const direction of [1, -1]) {
    const scores = (await table.locator('tbody .rating strong').allTextContents()).map(Number);
    expect(scores).toEqual([...scores].sort((a, b) => (b - a) * direction));
    await table.getByRole('button', { name: 'Combined score' }).click();
  }
  await rows.filter({ hasText: 'Hy4.1 Flash' }).locator('.model').click();
  await expect(page).toHaveURL(/\/directions#hy4$/);
  await expect(page.getByRole('heading', { name: 'Hy4.1 Flash' })).toBeVisible();
});

test('a model row opens its per-game results with peer points and intervals', async ({ page }) => {
  await open(page, '/');
  const data = await leaderboardRows(page, 'Model leaderboard');
  const top = data.find((r) => r.score !== null)!;
  const table = page.getByRole('table', { name: 'Model leaderboard' });
  const row = table.locator('tbody tr', { has: page.locator(`a[href="${top.href}"]`) });
  await row.locator('.model').click();
  await expect(page).toHaveURL(new RegExp(top.href!.replace(/\//g, '\\/') + '$'));
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(top.name);
  const games = page.getByRole('table', { name: top.name + ' results by game' });
  const gameRows = games.locator('tbody tr');
  expect(await gameRows.count()).toBe(top.games);
  expect(top.games).toBeGreaterThanOrEqual(1);
  for (let i = 0; i < (await gameRows.count()); i++) {
    const cells = await gameRows.nth(i).locator('td').allTextContents();
    const pct = Number(cells[2].match(/(\d+(?:\.\d+)?)%/)?.[1]);
    const matches = Number(cells[3].replace(/[^0-9]/g, ''));
    const points = Number(cells[4].replace(/[^0-9.]/g, ''));
    expect(pct, cells.join(' ')).toBeGreaterThanOrEqual(0);
    expect(pct, cells.join(' ')).toBeLessThanOrEqual(100);
    expect(matches, cells.join(' ')).toBeGreaterThan(0);
    expect(points, cells.join(' ')).toBeGreaterThanOrEqual(0);
    expect(points, cells.join(' ')).toBeLessThanOrEqual(matches);
    expect(pct, cells.join(' ')).toBeCloseTo((100 * points) / matches, 0);
  }
  await expect(gameRows.first().locator('.bounds')).toHaveCount(0);
  await expect(gameRows.first().locator('.screen-reader')).toHaveCount(0);
});

test('methodology keeps match counts, tool aliases and setup pooling accurate', async ({
  page
}) => {
  await open(page, '/methodology');
  await expect(page.locator('#games')).toContainText('match count frozen for that game');
  await expect(page.locator('#games')).not.toContainText('40 matches');
  await expect(page.locator('#rating')).toContainText(
    "points from all of a model's setups are pooled"
  );
});

test('old view links open the model table', async ({ page }) => {
  for (const query of ['?view=chart', '?view=compare', '?group=setup']) {
    await open(page, '/' + query);
    await expect(page.getByRole('table', { name: 'Model leaderboard' })).toBeVisible();
    await expect(page.locator('main table')).toHaveCount(1);
  }
});

test('the leaderboard toggles between the table and the Pareto chart', async ({ page }) => {
  await open(page, '/');
  const board = page.locator('#leaderboard');
  await board.getByRole('button', { name: 'Pareto' }).click();
  await expect(page).toHaveURL(/view=pareto/);
  await expect(board.getByRole('table')).toHaveCount(0);
  await expect(board.getByRole('link', { name: /^Gemini Helium.*on the frontier$/ })).toBeVisible();
  await board.getByRole('combobox', { name: 'Game' }).selectOption('rs_harmonies');
  await expect(page).toHaveURL(/cost=rs_harmonies/);
  await expect(board.getByRole('link', { name: /on the frontier$/ })).toHaveCount(3);
  await board.getByRole('button', { name: 'Table' }).click();
  await expect(board.getByRole('table', { name: 'Model leaderboard' })).toBeVisible();
  await expect(page).not.toHaveURL(/view=|cost=/);
});

test('one combined leaderboard lists every tested model without summary metadata', async ({
  page
}) => {
  await open(page, '/');
  await expect(page.locator('#leaderboard .summary')).toHaveCount(0);
  await expect(page.getByText(/models ranked/)).toHaveCount(0);
  await expect(page.getByText(/Latest results/)).toHaveCount(0);
  await expect(page.getByRole('heading', { name: 'Earlier-league ratings' })).toHaveCount(0);
  await expect(page.getByText('v7 pilot', { exact: true })).toHaveCount(0);
  const data = await leaderboardRows(page, 'Model leaderboard');
  expect(data.length).toBeGreaterThanOrEqual(11);
  expect(data.filter((r) => r.place !== null).length).toBeGreaterThanOrEqual(1);
  expectRankedOrder(data);
  const table = page.getByRole('table', { name: 'Model leaderboard' });
  const sonnetRow = data.find((r) => r.name === 'Claude Sonnet 5.5')!;
  expect(sonnetRow, 'Claude Sonnet 5.5 row').toBeTruthy();
  expect(sonnetRow.score).not.toBeNull();
  expect(sonnetRow.games).toBeGreaterThanOrEqual(1);
  const sonnet = table.locator('tbody tr', { hasText: 'Claude Sonnet 5.5' });
  await sonnet.locator('.model').click();
  await expect(page).toHaveURL(/\/models\/claude-sonnet-5-5$/);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Claude Sonnet 5.5');
  const leagues = page.getByRole('table', { name: 'Claude Sonnet 5.5 results by game' });
  expect(await leagues.locator('tbody tr').count()).toBe(sonnetRow.games);
  await fits(page);
});

test('scored results stay separate from pending comparisons', async ({ page }) => {
  // Helium is scored in both the original comparison and the new Dune field.
  await open(page, '/models/gemini-helium');
  await expect(page.getByRole('heading', { name: 'Archived, awaiting evaluation' })).toHaveCount(0);
  await expect(
    page.getByRole('table', { name: 'Gemini Helium results by game' }).locator('tbody tr')
  ).toHaveCount(9);
  await open(page, '/games/backgammon');
  await expect(page.locator('.pending-note')).toHaveCount(0);
  await expect(
    page.getByRole('table', { name: 'Backgammon (OpenSpiel) results' }).locator('tbody tr')
  ).toHaveCount(tableRows('backgammon'));
  await fits(page);
});

test('game results show one table per game with no comparison dropdown', async ({ page }) => {
  await open(page, '/games');
  await expect(page.locator('ol[aria-label="Games"] > li').first()).toContainText('Chess');
  await expect(page.getByText('Partial', { exact: true })).toHaveCount(0);
  await expect(page.getByText('Unscored', { exact: true })).toHaveCount(0);
  await expect(page.locator('#earlier')).toHaveCount(0);
  for (const [path, name, count] of [
    ['/games/rs_dune_native', 'Dune: Imperium (Rust) results', tableRows('rs_dune_native')],
    ['/games/rs_dune_imperium', 'Dune: Imperium (WASM) results', tableRows('rs_dune_imperium')],
    ['/games/backgammon', 'Backgammon (OpenSpiel) results', tableRows('backgammon')],
    ['/games/rs_harmonies', 'Harmonies results', tableRows('rs_harmonies')]
  ] as const) {
    await open(page, path);
    const table = page.getByRole('table', { name });
    await expect(table).toHaveCount(1);
    await expect(table.locator('tbody tr')).toHaveCount(count);
    await expect(page.locator('select')).toHaveCount(0);
    await expect(page.getByText(/peer matches · Match points/)).toHaveCount(0);
    await expect(page.getByRole('heading', { name: 'Results', exact: true })).toHaveCount(1);
    await expect(page.getByText(/earlier leagues|browse leagues|honor system/i)).toHaveCount(0);
    await fits(page);
  }
  await open(page, '/games/backgammon?cohort=t3_gapfill_20261128%2Fleague#results');
  await expect(page.getByRole('link', { name: 'All models' })).toHaveCount(0);
  await expect(page.getByText('28 Nov 2026 results')).toHaveCount(0);
  await expect(
    page.getByRole('table', { name: 'Backgammon (OpenSpiel) results' }).locator('tbody tr')
  ).toHaveCount(tableRows('backgammon'));
  await open(page, '/games/rs_harmonies?cohort=sonnet_effort_20261217#results');
  await expect(page.locator('select')).toHaveCount(0);
  await expect(
    page.getByRole('table', { name: 'Harmonies results' }).locator('tbody tr')
  ).toHaveCount(5);
  await page.getByRole('link', { name: 'All models' }).click();
  await expect(
    page.getByRole('table', { name: 'Harmonies results' }).locator('tbody tr')
  ).toHaveCount(tableRows('rs_harmonies'));
  await fits(page);
});

test('game results pages link to BoardGameGeek and mark original games as variants', async ({
  page
}) => {
  await open(page, '/games/amazons8');
  await expect(page.getByRole('link', { name: 'BoardGameGeek' })).toHaveAttribute(
    'href',
    'https://boardgamegeek.com/boardgame/2125/amazons'
  );
  await open(page, '/games/tag_dominion');
  await expect(page.getByRole('link', { name: 'BoardGameGeek' })).toHaveAttribute(
    'href',
    'https://boardgamegeek.com/boardgame/36218/dominion'
  );
  await open(page, '/games/nv_bidding_m');
  await expect(page.getByRole('link', { name: 'BoardGameGeek' })).toHaveCount(0);
  await expect(page.getByText(/Original benchmark game/)).toBeVisible();
  await expect(page.getByRole('link', { name: "Variant of Liar's Dice" })).toHaveAttribute(
    'href',
    'https://boardgamegeek.com/boardgame/45/liars-dice'
  );
  await open(page, '/games/nv_dice_m');
  await expect(page.getByRole('link', { name: 'Variant of Pig' })).toHaveAttribute(
    'href',
    'https://boardgamegeek.com/boardgame/161130/pig'
  );
  await fits(page);
});

test('a game page carries its settings and instructions in the HTML and as Markdown', async ({
  page,
  request
}) => {
  const html = await (await request.get('/games/chess')).text();
  for (const text of [
    '<title>Chess',
    'https://bgrsibench.eamag.me/og/chess.jpg',
    'href="/games/chess.md"',
    '200 ms per move',
    'python -m arena check',
    'Stockfish 15.1'
  ])
    expect(html).toContain(text);
  expect((await request.get('/og/chess.jpg')).headers()['content-type']).toContain('image/jpeg');
  const markdown = await request.get('/games/poker.md');
  expect(markdown.headers()['content-type']).toBe('text/markdown; charset=utf-8');
  expect(await markdown.text()).toContain('python -m arena package');
  await open(page, '/games/harmonies');
  await expect(page).toHaveURL(/\/games\/rs_harmonies$/);
  await expect(page.getByRole('link', { name: 'Play Harmonies' })).toBeVisible();
  await expect(
    page.locator('#price').getByRole('link', { name: /on the frontier$/ })
  ).not.toHaveCount(0);
  await open(page, '/games/chess');
  await expect(page.getByRole('link', { name: /^Play Chess/ })).toHaveCount(0);
  await fits(page);
  await open(page, '/games/tag_sushigo');
  await expect(page.getByRole('link', { name: 'Enter your bot' })).toHaveCount(0);
  await fits(page);
});

test('play and build links expose every shared challenge', async ({ page, isMobile }) => {
  await open(page, '/games?latest=1');
  await expect(page.locator('.directory a')).toHaveCount(latestGames().length);
  await expect(page.locator('.directory')).toContainText(latestGames()[0]);
  await page.getByRole('link', { name: 'Play a bot' }).last().click();
  await page.getByRole('button', { name: /^Backgammon/ }).click();
  await expect(page.getByRole('link', { name: 'Start match' })).toHaveAttribute(
    'href',
    '/play/backgammon?bot=wildbg'
  );
  await page.getByRole('button', { name: /Racer/ }).click();
  await expect(page.getByRole('link', { name: 'Start match' })).toHaveAttribute(
    'href',
    '/play/backgammon?bot=racer'
  );
  await expect(page.getByRole('link', { name: 'Backgammon on BoardGameGeek' })).toHaveAttribute(
    'href',
    'https://boardgamegeek.com/boardgame/2397/backgammon'
  );
  await expect(page.locator('[href*="_local"]')).toHaveCount(0);
  if (isMobile || (page.viewportSize()?.width ?? 0) < 1000) {
    const menu = page.getByRole('button', { name: 'Open navigation' });
    await menu.click();
    await page.keyboard.press('Escape');
    await expect(menu).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(page.locator('nav a').first()).toBeFocused();
    await page.locator('header .logo').focus();
    await expect(menu).toHaveAttribute('aria-expanded', 'false');
    await menu.click();
  }
  const buildLink = page.locator('header').getByRole('link', { name: 'Build a bot' }).first();
  await expect(buildLink).toHaveAttribute('href', '/build/backgammon');
  await buildLink.click();
  await expect(page).toHaveURL(/\/build\/backgammon$/);
  for (const game of starterGames) {
    await page.locator('#idea a[href="/build/' + game.key + '"]').click();
    await expect(page.getByRole('heading', { name: 'Build it yourself' })).toHaveCount(0);
    await expect(page.locator('details')).toHaveCount(0);
    await expect(page.getByRole('link', { name: 'GitHub repo' })).toHaveAttribute(
      'href',
      'https://github.com/eamag/bgrsibench'
    );
    await expect(page.getByRole('heading', { name: 'Submit to the leaderboard' })).toBeVisible();
    await expect(page.locator('aside')).toContainText(game.moveMs + ' ms per move');
    await expect(page.locator('aside')).toContainText('60 min');
    await expect(page.locator('aside')).toContainText('20 MiB');
    if (['harmonies', 'backgammon', 'dune', 'poker'].includes(game.key))
      await expect(page.locator('aside .board svg')).toHaveCount(1);
    else await expect(page.locator('aside .board')).toHaveCount(0);
    const play = page.locator('aside a[href^="/play?game="]');
    if (game.play) await expect(play).toHaveAttribute('href', '/play?game=' + game.key);
    else await expect(play).toHaveCount(0);
    const results = page.locator('aside a[href^="/games/"]');
    await expect(results).toHaveAttribute('href', '/games/' + game.id);
    await expect(page.locator('aside a[href^="https://boardgamegeek.com/"]')).toHaveAttribute(
      'href',
      game.bgg
    );
    await fits(page);
  }
  await fits(page);
});

test('one prompt leads to an agent brief and GitHub repo without zip downloads', async ({
  page,
  baseURL,
  request,
  isMobile
}) => {
  await page.addInitScript(() =>
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText: async (text: string) => sessionStorage.setItem('test-copy', text) }
    })
  );
  await open(page, '/build/backgammon');
  for (const { key: game } of starterGames) {
    await page.locator('#idea a[href="/build/' + game + '"]').click();
    const url = '/build/' + game;
    const brief = url + '.txt';
    await expect(page.locator('.prompt')).toContainText(baseURL + brief);
    await expect(page.locator('.prompt')).toContainText('strongest');
    await expect(page.locator('.prompt')).not.toContainText('beats the starter');
    await page.getByRole('button', { name: 'Copy prompt' }).click();
    expect(await page.evaluate(() => sessionStorage.getItem('test-copy'))).toContain(
      baseURL + brief
    );
    const html = await (await request.get(url)).text();
    expect(html).toContain('href="' + brief + '"');
    const text = await request.get(brief);
    expect(text.headers()['content-type']).toContain('text/plain');
    const body = await text.text();
    expect(body).toContain('https://github.com/eamag/bgrsibench');
    expect(body).toContain('dev.log');
    expect(body).toContain('run.json');
    expect(body).toContain('NOTES.md');
    expect(body).toContain('manifest.toml');
    expect(body).toContain('python -m arena check');
    expect(body).toContain('Open a pull request');
    expect(body).not.toContain('.zip');
    expect(body).not.toContain('beats the random starter');
    expect((await request.get(url + '.zip')).status()).toBe(404);
    await fits(page);
  }
  await open(page, '/games/rs_harmonies');
  if (isMobile || (page.viewportSize()?.width ?? 0) < 1000) {
    await page.getByRole('button', { name: 'Open navigation' }).click();
  }
  await expect(
    page.locator('header').getByRole('link', { name: 'Build a bot' }).first()
  ).toHaveAttribute('href', '/build/backgammon');
  await open(page, '/build?game=rs_harmonies');
  await expect(page.locator('.prompt')).toContainText('/build/harmonies.txt');
});

test('blocked clipboard leaves the entire prompt selected', async ({ page }) => {
  await page.addInitScript(() =>
    Object.defineProperty(navigator, 'clipboard', { value: undefined })
  );
  await page.setViewportSize({ width: 320, height: 680 });
  await open(page, '/build');
  await page.getByRole('button', { name: 'Copy prompt' }).click();
  await expect(page.getByRole('status')).toContainText('Prompt selected');
  expect(await page.evaluate(() => window.getSelection()?.toString())).toBe(
    await page.locator('.prompt').textContent()
  );
  await fits(page);
});

test('unavailable opponents and public play links are explicit', async ({ page }) => {
  await open(page, '/play?game=harmonies&model=mistral-large-4-vibe');
  await expect(page.getByRole('alert')).toContainText('No match has been started');
  await expect(page.getByRole('button', { name: 'Start match' })).toBeDisabled();
  for (const name of ['Smart', 'MCTS', 'Greedy']) {
    await expect(page.getByRole('button', { name: new RegExp('^' + name) })).toBeVisible();
  }
  await expect(page.getByRole('link', { name: 'Benchmark standings' })).toHaveAttribute(
    'href',
    '/games/rs_harmonies'
  );
  await page.getByRole('button', { name: /^MCTS/ }).click();
  await expect(page.getByRole('link', { name: 'Start match' })).toHaveAttribute(
    'href',
    '/play/harmonies?bot=mcts&seat=1&autostart=1'
  );

  await open(page, '/play/harmonies?bot=mistral&autostart=1');
  await expect(page.getByRole('alert')).toContainText('No game was started automatically');
  await expect(page.locator('main.home')).toBeVisible();

  await open(page, '/models/mistral-large-4');
  await expect(page.getByRole('link', { name: 'Harmonies practice port' })).toHaveCount(0);

  await open(page, '/play?game=dune');
  await expect(page.locator('.games button.dune')).toContainText('Dune: Imperium');
  await expect(page.getByRole('link', { name: 'Dune: Imperium on BoardGameGeek' })).toHaveAttribute(
    'href',
    'https://boardgamegeek.com/boardgame/316554/dune-imperium'
  );
  await expect(page.getByRole('link', { name: 'Start match' })).toHaveAttribute(
    'href',
    '/play/dune'
  );
  await fits(page);
});

test('a hand of poker can be played against the bot', async ({ page }) => {
  await open(page, '/play?game=poker');
  await page.getByRole('link', { name: 'Start match' }).click();
  const status = page.locator('[role=status][data-status]');
  await expect(page.getByRole('group', { name: 'Your cards' }).getByRole('img')).toHaveCount(2);
  await expect(page.getByTestId('table').getByLabel('Hidden card')).toHaveCount(2);
  const next = page.getByRole('button', { name: 'Next hand' });
  for (let move = 0; move < 30; move++) {
    await expect(status).toHaveAttribute('data-status', 'ready', { timeout: 30000 });
    if (await next.isVisible()) break;
    await page.getByRole('button', { name: /^(Check|Call \d+)$/ }).click();
  }
  await expect(status).toContainText(/You (win|lose) \d+ chips?|Split pot/);
  await page.getByRole('checkbox', { name: /^Show the bot/ }).check();
  await expect(page.getByTestId('table').getByLabel('Hidden card')).toHaveCount(0);
  await next.click();
  await expect(page.getByTestId('table')).toContainText('Hand 2 of 50');
  await expect(page.getByTestId('table').getByLabel('Hidden card')).toHaveCount(2);
  await fits(page);
});

// Every WASM binary the public site may ship, pinned by content.
const PUBLIC_WASM: [RegExp, string][] = [
  [
    /^nard\/wasm\/wildbg_engine_bg\.wasm$/,
    '9a5e92147427a7e05e182b25ecb9db252c20eed1fe89a5149df115525c493598'
  ],
  [
    /^_app\/immutable\/assets\/harmonies_wasm_bg\.[\w-]+\.wasm$/,
    '241049eceb1b989bf463ad3b4f66a0f55feb8e9cca43cb9841a0d3122af9c980'
  ],
  [
    /^_app\/immutable\/assets\/harmonies_referee\.[\w-]+\.wasm$/,
    '4e1b73cc8239558aaa2bc8f89bef49729a27af72adc9877107fdbe7bd5ae6252'
  ],
  [
    /^_app\/immutable\/assets\/dune_engine\.[\w-]+\.wasm$/,
    '4e9377ce8576d294784ecb44045decc174e28b964904b712750643649edda5d5'
  ],
  [
    /^_app\/immutable\/assets\/poker_engine\.[\w-]+\.wasm$/,
    '3adbc369153c556f49b4933ae774b76767f308e4916315ccdf86cbfb9b6ba0b3'
  ],
  [
    /^play\/bots\/sonnet\/poker\.wasm$/,
    'b73737e9fdf9bb565c739837023a4cbff2b007ddffdea77e4fe258aba47494bb'
  ],
  [
    /^play\/bots\/mistral\/backgammon\.wasm$/,
    'f6ce60a4a921609136faa39baa9e904a7949fe1f13e5c8fee71417c07310398b'
  ],
  [
    /^play\/bots\/mistral\/harmonies\.wasm$/,
    'fc33352a9c8da27960f96eaf173a6ec7af98f9a8a1bb8a8e1127e41b76bb2046'
  ],
  [
    /^play\/bots\/mistral\/dune\.wasm$/,
    'a1b0a9d2ec86bfee1d8ac40a8a24d6c83d1a18d91373704a619495cc270e293d'
  ]
];

test('Cloudflare serves prerendered routes, CSVs and real 404s without private files @audit', async ({
  request
}) => {
  const home = await request.get('/');
  expect(home.headers()['x-content-type-options']).toBe('nosniff');
  expect(await home.text()).toContain('Mistral Large 4');
  for (const path of [
    '/games/amazons8',
    '/models/hy4-flash',
    '/methodology',
    '/data/combined.csv',
    '/data/matchups.csv',
    '/data/results.csv',
    '/data/runs.json'
  ]) {
    const response = await request.get(path);
    expect(response.status(), path).toBe(200);
    if (path.endsWith('.csv')) expect(response.headers()['content-type']).toContain('text/csv');
  }
  for (const path of [
    '/_local/practice',
    '/_local/runs',
    '/_local/bots/gemini_helium.wasm',
    '/_local/bots/backgammon_helium.wasm',
    '/_local/bots/backgammon_sonnet.wasm',
    '/_local/bots/mistral.wasm',
    '/_local/dune/app.html',
    '/arena/dist/index.html',
    '/pilot.json',
    '/data/ratings.csv',
    '/data/setups.csv',
    '/archive',
    '/research',
    '/games/rs_harmonies2',
    '/models/missing'
  ]) {
    expect((await request.get(path)).status(), path).toBe(404);
  }
  const dir = resolve('.svelte-kit/cloudflare/client');
  for (const file of readdirSync(dir, { recursive: true, encoding: 'utf8' })) {
    expect(file).not.toMatch(/\.(?:py|jsonl|map|rs)$/);
    if (file.endsWith('.wasm')) {
      const pinned = PUBLIC_WASM.find(([name]) => name.test(file));
      expect(pinned, `Unexpected Wasm asset in public bundle: ${file}`).toBeDefined();
      const bytes = readFileSync(resolve(dir, file));
      expect(bytes.includes('/Users/'), file).toBe(false);
      expect(createHash('sha256').update(bytes).digest('hex'), file).toBe(pinned![1]);
      continue;
    }
    if (!/\.(?:js|css|html|json|csv|txt)$/.test(file)) continue;
    const text = readFileSync(resolve(dir, file), 'utf8');
    if (!/^build\/[\w-]+\.txt$/.test(file)) expect(text, file).not.toContain('acp.jsonl');
    expect(text, file).not.toMatch(
      /_local\/(?:practice|bots|dune|runs)|\/Users\/|seed_key|AGFzbQE|TRACKA_|BENCH_|heldout\/|huggingface\.co\/datasets\/(?!eamag\/bgrsibench\/)/
    );
  }
});

test('every internal link on prerendered pages has a destination @audit', async ({ page }) => {
  const files = readdirSync(resolve('.svelte-kit/cloudflare/client'), {
    recursive: true,
    encoding: 'utf8'
  });
  const pages = files.filter((file) => file.endsWith('.html') && file !== '404.html');
  const anchors = new Map<string, Set<string>>();
  const links: { from: string; to: URL }[] = [];
  for (const file of pages) {
    const path = file === 'index.html' ? '/' : '/' + file.slice(0, -5);
    const response = await page.goto(path);
    expect(response?.status(), path).toBe(200);
    const { ids, hrefs } = await page.evaluate(() => ({
      ids: Array.from(document.querySelectorAll('[id]'), (el) => el.id),
      hrefs: Array.from(document.links)
        .filter((link) => link.origin === location.origin)
        .map((link) => link.href)
    }));
    expect(new Set(ids).size, 'Duplicate IDs on ' + path).toBe(ids.length);
    anchors.set(path, new Set(ids));
    for (const href of hrefs) links.push({ from: path, to: new URL(href) });
  }
  for (const { from, to } of links) {
    const destination = anchors.get(to.pathname);
    const exists = destination
      ? !to.hash || destination.has(to.hash.slice(1))
      : files.includes(to.pathname.slice(1));
    expect(exists, from + ' links to ' + to.href).toBe(true);
  }
});

test('the leaderboard adapts to narrow screens without a download control @audit', async ({
  page
}) => {
  await open(page, '/');
  for (const width of [
    320, 360, 375, 389, 390, 412, 468, 469, 500, 640, 641, 760, 761, 768, 800, 806, 880, 925, 970,
    981, 1061, 1160, 1280
  ]) {
    await page.setViewportSize({ width, height: 900 });
    await fits(page);
    await expect(page.locator('#leaderboard [download]')).toHaveCount(0);
    await expect(page.locator('#leaderboard .summary')).toHaveCount(0);
  }
});

test('main views meet accessibility checks and fit on small screens @audit', async ({ page }) => {
  test.setTimeout(150000);
  for (const [width, colorScheme] of [
    [320, 'light'],
    [1280, 'light'],
    [1280, 'dark']
  ] as const) {
    await page.setViewportSize({ width, height: 900 });
    await page.emulateMedia({ colorScheme });
    for (const path of [
      '/',
      '/?view=compare',
      '/?view=chart',
      '/?view=pareto',
      '/games',
      '/directions',
      '/games/amazons8',
      '/games/clobber88',
      '/games/tag_virus',
      '/games/chess',
      '/models/deepseek-v4-1-flash-1017',
      '/models/claude-sonnet-5-5',
      '/play',
      '/play/dune',
      '/play/dune/strategy',
      '/play/poker',
      '/build',
      '/methodology',
      '/build?game=harmonies'
    ]) {
      await page.goto(path);
      // "Passage League" is a faction in the Dune practice game, not the benchmark's old name for its results.
      const visibleText = (await page.locator('body').innerText()).replaceAll('Passage League', '');
      expect(visibleText, path).not.toMatch(/league/i);
      if (path.startsWith('/?view=')) {
        await expect(
          path.includes('pareto')
            ? page.getByRole('combobox', { name: 'Game' })
            : page.getByRole('table', { name: 'Model leaderboard' })
        ).toBeVisible();
      }
      await page.evaluate(() => document.fonts.ready);
      await fits(page);
      const { violations } = await new AxeBuilder({ page }).analyze();
      expect
        .soft(
          violations.map((v) => [v.id, v.nodes.map((n) => n.target)]),
          width + 'px ' + colorScheme + ' ' + path
        )
        .toEqual([]);
    }
  }
});

test('the site follows the system color scheme and Harmonies stays on paper', async ({ page }) => {
  const background = (selector: string) =>
    page.locator(selector).evaluate((e) => getComputedStyle(e).backgroundColor);
  await page.emulateMedia({ colorScheme: 'light' });
  await open(page, '/');
  expect(await background('html')).toBe('rgb(255, 255, 255)');
  await page.emulateMedia({ colorScheme: 'dark' });
  expect(await background('html')).toBe('rgb(18, 18, 25)');
  await open(page, '/play/harmonies/strategy');
  expect(await background('.harmonies-stage')).toBe('rgb(242, 228, 194)');
  expect(
    await page.locator('.harmonies-stage').evaluate((e) => getComputedStyle(e).colorScheme)
  ).toBe('light');
});

test('Nard plays Backgammon without private files', async ({ page }) => {
  await page.goto('/games/backgammon');
  await page.getByRole('link', { name: 'Play Backgammon' }).click();
  const picker = page.getByRole('combobox', { name: 'Opponent' });
  await expect(picker).toHaveValue('wildbg');
  await expect(picker.locator('option')).toHaveText([
    'WildBG',
    'Racer',
    'Mistral 5 Flash',
    '2 players'
  ]);
  await picker.selectOption('racer');
  await expect(page.locator('.opponent-line strong')).toHaveText('Racer');
  await playTurn(page);
  await page.goto('/play/backgammon?bot=helium');
  await expect(page.getByText(/opponent is unavailable/)).toBeVisible();
});
