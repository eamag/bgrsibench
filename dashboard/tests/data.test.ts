import { describe, expect, test } from 'bun:test';
import { existsSync, readFileSync } from 'node:fs';
import { parse } from 'csv-parse/sync';
import {
  resultsCSV,
  loadCohorts,
  parseCosts,
  parseBotArchive,
  parsePending,
  parseCohorts,
  readScores,
  type RecordRow
} from '../scripts/data.ts';
import { cohortName, records, resultLabel } from '../src/lib/data.ts';
import { bggLinks, bggVariants, variantFor } from '../src/lib/bgg.ts';
import { cohortOrder, cohortPreference, combinedScores } from '../src/lib/combined.ts';
import { costPoints, frontier, minGames } from '../src/lib/cost.ts';
import {
  catalog,
  cohortDate,
  currentGames,
  latestPeerCohort,
  latestPeerDate,
  practiceFor
} from '../src/lib/scores.ts';
import * as directions from '../src/lib/directions.ts';
import { cohortLabels } from '../src/lib/generated/cohorts.ts';
const read = (path: string) => readFileSync(new URL(path, import.meta.url), 'utf8');

describe('Public results', () => {
  test('the scores reject operational columns, wrong counts and unsupported cohorts', () => {
    const csv = read('../data/results.csv');
    const parseScores = (input: string) => readScores(input, cohortPreference);
    expect(parseScores(csv)).toEqual(records);
    expect(() => parseScores(csv.replace('forfeits', 'internal'))).toThrow();
    expect(() => parseScores(csv.replace('Peer scores', 'Reference test'))).toThrow();
    expect(() => parseScores(csv.replace(records[0].cohort, 'unknown'))).toThrow();
  });

  test('one combined score ranks every model with peer scoring games', () => {
    const { models: combined, games } = combinedScores(records);
    const peerGameIds = new Set(
      records
        .filter((r) => r.result === 'Peer scores' && r.model && r.model !== 'Built-in bots')
        .map((r) => r.game_id)
    );
    expect(games).toBe(peerGameIds.size);
    expect(games).toBeGreaterThanOrEqual(24);
    expect(new Set(combined.map((m) => m.name))).toEqual(new Set(records.map((r) => r.model)));
    expect(new Set(combined.map((m) => m.slug)).size).toBe(combined.length);
    const ranked = combined.filter((m) => m.place !== null);
    const unranked = combined.filter((m) => m.place === null);
    expect(ranked.length).toBeGreaterThanOrEqual(1);
    // Ranked models sort by score descending; unranked follow, also by
    // score descending with scoreless models last.
    expect(combined.slice(0, ranked.length)).toEqual(ranked);
    for (let i = 1; i < ranked.length; i++) {
      expect(ranked[i - 1].score!).toBeGreaterThanOrEqual(ranked[i].score! - 1e-9);
    }
    for (let i = 1; i < unranked.length; i++) {
      expect((unranked[i - 1].score ?? -1) + 1e-9).toBeGreaterThanOrEqual(unranked[i].score ?? -1);
    }
    for (const model of combined) {
      expect(model.records, model.name).toBe(records.filter((r) => r.model === model.name).length);
      // Canonical game scores pool the highest-preference cohort per game.
      for (const game of model.games) {
        const candidates = records.filter(
          (r) => r.model === model.name && r.game_id === game.game && r.result === 'Peer scores'
        );
        const best = Math.min(...candidates.map((r) => cohortOrder(r.cohort)));
        const picked = candidates.filter((r) => cohortOrder(r.cohort) === best);
        expect(game.cohort, model.name + '/' + game.game).toBe(picked[0].cohort);
        expect(game.matches, model.name + '/' + game.game).toBe(
          picked.reduce((sum, r) => sum + Number(r.games), 0)
        );
        expect(game.points, model.name + '/' + game.game).toBe(
          picked.reduce((sum, r) => sum + Number(r.points), 0)
        );
        expect(game.pct, model.name + '/' + game.game).toBeCloseTo(
          (100 * game.points) / game.matches,
          9
        );
        expect(game.setups, model.name + '/' + game.game).toEqual(
          picked.map((r) => r.configuration).sort()
        );
      }
      const gameNamesSorted = [...model.games].sort(
        (a, b) => a.name.localeCompare(b.name, 'en') || a.game.localeCompare(b.game, 'en')
      );
      expect(model.games, model.name).toEqual(gameNamesSorted);
      if (model.games.length === 0) {
        expect(model.score, model.name).toBeNull();
        expect(model.interval, model.name).toBeNull();
        expect(model.place, model.name).toBeNull();
        continue;
      }
      expect(model.score!, model.name).toBeCloseTo(
        model.games.reduce((sum, g) => sum + g.pct, 0) / model.games.length,
        9
      );
      expect(model.score!, model.name).toBeGreaterThanOrEqual(0);
      expect(model.score!, model.name).toBeLessThanOrEqual(100);
      if (model.place === null) {
        // One game has no between-game variance, so it stays unranked.
        expect(model.games.length, model.name).toBe(1);
        expect(model.interval, model.name).toBeNull();
      } else {
        expect(model.interval, model.name).not.toBeNull();
        const [lo, hi] = model.interval!;
        expect(lo, model.name).toBeLessThanOrEqual(model.score! + 1e-9);
        expect(hi, model.name).toBeGreaterThanOrEqual(model.score! - 1e-9);
        expect(lo, model.name).toBeGreaterThanOrEqual(0);
        expect(hi, model.name).toBeLessThanOrEqual(100);
        expect(lo, model.name).toBeLessThanOrEqual(hi);
        expect(model.place, model.name).toBe(
          1 + ranked.filter((r) => r.score! > model.score! + 1e-9).length
        );
        expect(model.tied, model.name).toBe(
          ranked.filter((r) => Math.abs(r.score! - model.score!) <= 1e-9).length > 1
        );
      }
    }
    expect(() =>
      combinedScores([
        ...records,
        { ...records[0], cohort: 'brand_new_cohort', result: 'Peer scores', score_pct: '50' }
      ])
    ).toThrow(/Unknown peer scoring cohort/);
  });

  test('combined scoring math, ties and pooling are exact on a synthetic field', () => {
    const peer = (
      model: string,
      game_id: string,
      game: string,
      cohort: string,
      points: number,
      games: number,
      configuration = ''
    ) => ({
      model,
      configuration,
      cohort,
      result: 'Peer scores',
      game_id,
      game,
      score_pct: String((100 * points) / games),
      points: String(points),
      games: String(games)
    });
    const rows = [
      // Alpha pools two setups in its canonical Amazons-like game: 30/50 + 50/50.
      peer('Alpha', 'ga', 'Game A', 'nov_league_20261130', 30, 50, 'Cfg X'),
      peer('Alpha', 'ga', 'Game A', 'nov_league_20261130', 50, 50, 'Cfg Y'),
      peer('Alpha', 'gb', 'Game B', 'nov_league_20261130', 60, 100),
      peer('Alpha', 'gc', 'Game C', 'nov_league_20261130', 70, 100),
      peer('Beta', 'ga', 'Game A', 'nov_league_20261130', 50, 100),
      // The archive replay of Beta's Game B must not replace the canonical league.
      peer('Beta', 'gb', 'Game B', 'nov_league_20261130', 50, 100),
      peer('Beta', 'gb', 'Game B', '2026-11 archive', 100, 100),
      peer('Beta', 'gc', 'Game C', 'nov_league_20261130', 50, 100),
      peer('Gamma', 'ga', 'Game A', 'nov_league_20261130', 40, 100),
      peer('Gamma', 'gb', 'Game B', 'nov_league_20261130', 60, 100),
      peer('Gamma', 'gc', 'Game C', 'nov_league_20261130', 50, 100),
      peer('Zeta', 'ga', 'Game A', 'nov_league_20261130', 30, 100),
      peer('Zeta', 'gb', 'Game B', 'nov_league_20261130', 40, 100),
      peer('Zeta', 'gc', 'Game C', 'nov_league_20261130', 50, 100),
      // One peer game: scored but unranked, sorted after the ranked block.
      peer('Delta', 'ga', 'Game A', 'nov_league_20261130', 90, 100),
      {
        model: 'Epsilon',
        configuration: '',
        cohort: 'nov_league_20261130',
        result: 'Reference test',
        game_id: 'ga',
        game: 'Game A',
        score_pct: '50',
        points: '50',
        games: '100'
      }
    ];
    const { models: field, games } = combinedScores(rows);
    expect(games).toBe(3);
    expect(field.map((m) => [m.name, m.place, m.tied])).toEqual([
      ['Alpha', 1, false],
      ['Beta', 2, true],
      ['Gamma', 2, true],
      ['Zeta', 4, false],
      ['Delta', null, false],
      ['Epsilon', null, false]
    ]);
    const byName = new Map(field.map((m) => [m.name, m]));
    expect(byName.get('Alpha')!.score).toBe(70);
    expect(byName.get('Alpha')!.interval![0]).toBeCloseTo(45.15862288105021, 9);
    expect(byName.get('Alpha')!.interval![1]).toBeCloseTo(94.8413771189498, 9);
    expect(byName.get('Alpha')!.games.find((g) => g.game === 'ga')).toMatchObject({
      pct: 80,
      matches: 100,
      points: 80,
      setups: ['Cfg X', 'Cfg Y']
    });
    expect(byName.get('Alpha')!.records).toBe(4);
    expect(byName.get('Beta')!.score).toBe(50);
    expect(byName.get('Beta')!.interval).toEqual([50, 50]);
    expect(byName.get('Beta')!.games.find((g) => g.game === 'gb')).toMatchObject({
      cohort: 'nov_league_20261130',
      pct: 50
    });
    expect(byName.get('Beta')!.records).toBe(4);
    expect(byName.get('Gamma')!.score).toBe(50);
    expect(byName.get('Gamma')!.interval![0]).toBeCloseTo(25.158622881050213, 9);
    expect(byName.get('Zeta')!.score).toBe(40);
    expect(byName.get('Zeta')!.interval![0]).toBeCloseTo(15.158622881050213, 9);
    expect(byName.get('Delta')!.score).toBe(90);
    expect(byName.get('Delta')!.interval).toBeNull();
    expect(byName.get('Epsilon')!.score).toBeNull();
    expect(byName.get('Epsilon')!.games).toEqual([]);
  });

  test('downloads match the peer scores and exclude operational columns', () => {
    const published: RecordRow[] = parse(read('../static/data/results.csv'), { columns: true });
    expect(published).toEqual(records);
    expect(Object.keys(published[0])).toEqual([
      'game',
      'game_id',
      'model',
      'configuration',
      'cohort',
      'result',
      'score_metric',
      'score_pct',
      'score_95_low',
      'score_95_high',
      'interval_method',
      'points',
      'games',
      'builds',
      'forfeits'
    ]);
    const { models: combined } = combinedScores(records);
    const combinedCsv: Record<string, string>[] = parse(read('../static/data/combined.csv'), {
      columns: true
    });
    expect(combinedCsv).toHaveLength(combined.length);
    for (const [i, model] of combined.entries()) {
      expect(combinedCsv[i].model, model.name).toBe(model.name);
      expect(combinedCsv[i].games, model.name).toBe(String(model.games.length));
      expect(combinedCsv[i].records, model.name).toBe(String(model.records));
      if (model.score === null) expect(combinedCsv[i].score_pct, model.name).toBe('');
      else expect(Number(combinedCsv[i].score_pct), model.name).toBeCloseTo(model.score, 3);
    }
  });

  test('CSV formula prefixes are escaped', () => {
    expect(resultsCSV([['=1+1', '+SUM(A1:A2)', '@SUM(1+1)']])).toContain(
      "'=1+1,'+SUM(A1:A2),'@SUM(1+1)"
    );
  });
});

describe('Launch snapshot metadata', () => {
  test('uses the latest valid dated peer cohort, not the older pilot timestamp', () => {
    expect(cohortDate('helium_20261221')).toBe('2026-12-21');
    expect(cohortDate('t3_gapfill_20261128/league')).toBe('2026-11-28');
    expect(cohortDate('2026-11 archive')).toBeNull();
    expect(cohortDate('bad_20260230')).toBeNull();
    expect(latestPeerCohort?.id).toBe('chess_poker_20261225');
    expect(latestPeerDate).toBe('25 Dec 2026');
  });
});

describe('Cohort registry', () => {
  test('preference and labels come from data/cohorts.toml', () => {
    const loaded = loadCohorts();
    expect(loaded.cohortPreference).toEqual([...cohortPreference]);
    expect(loaded.cohortLabels).toEqual(cohortLabels);
    expect(cohortPreference.length).toBeGreaterThanOrEqual(27);
    expect(new Set(cohortPreference).size).toBe(cohortPreference.length);
    expect(cohortPreference[0]).toBe('full_rr_20261223');
    for (const [i, id] of cohortPreference.entries()) expect(cohortOrder(id)).toBe(i);
    expect(() => cohortOrder('brand_new_cohort')).toThrow(/Unknown peer scoring cohort/);
    // Every peer scoring in the shipped archive is listed in the registry.
    for (const row of records) {
      if (row.result === 'Peer scores') expect(cohortPreference).toContain(row.cohort);
    }
    expect(cohortLabels).toEqual({
      full_rr_20261223: 'Round robin of every build · 23 Dec 2026',
      nov_league_20261130: '30 Nov 2026 results',
      nemotron_20261217: 'Nemotron and capped peers · 17 Dec 2026',
      '2026-11 archive': 'November 2026 results',
      't3_gapfill_20261128/league': '28 Nov 2026 results',
      harmonies_all_20261122: 'Harmonies 4-model run · 22 Nov 2026',
      sonnet_effort_20261217: 'Sonnet thinking levels · 17 Dec 2026',
      pente_four_systems_20261121: 'Pentegrammai 4-model run · 21 Nov 2026',
      muse_20261217: 'Muse Ember and peers · 17 Dec 2026',
      archive_peer_league_20261218: 'Breakthrough follow-up · 18 Dec 2026',
      dune_build_20261222: 'Dune · Helium, Mistral 5 Flash and Muse Ember · 22 Dec 2026',
      mistral5_harmonies_20261223: 'Harmonies · Mistral 5 Flash vs every build · 23 Dec 2026',
      chess_poker_20261225: 'Chess and poker · 25–27 Dec 2026'
    });
    expect(cohortName('nov_league_20261130')).toBe('30 Nov 2026 results');
    expect(cohortName('nemotron_20261217')).toBe('Nemotron and capped peers · 17 Dec 2026');
    expect(cohortName('sonnet_effort_20261217')).toBe('Sonnet thinking levels · 17 Dec 2026');
    expect(cohortName('2026-11 archive')).toBe('November 2026 results');
    expect(cohortName('t3_gapfill_20261128/league')).toBe('28 Nov 2026 results');
    expect(cohortName('capped_leagues_20261120')).toBe('Capped results 2026-11-20');
    expect(resultLabel('Peer scores')).toBe('Peer scores');
    expect(resultLabel('Controlled leagues')).toBe('Controlled results');
    // Unlabelled cohorts fall back to the generic formatter.
    expect(cohortName('ladder_20261122_sonnet')).toBe('Ladder 2026-11-22 sonnet');
    expect(cohortName('t3_leaderboard_20261127/league')).toBe('T3 leaderboard 2026-11-27');
  });

  test('cohort parsing validates duplicates and optional labels', () => {
    const parsed = parseCohorts(
      '[[cohorts]]\nid = "a_league"\nlabel = "A league"\n\n[[cohorts]]\nid = "b_league"\n'
    );
    expect(parsed.cohortPreference).toEqual(['a_league', 'b_league']);
    expect(parsed.cohortLabels).toEqual({ a_league: 'A league' });
    expect(() =>
      parseCohorts('[[cohorts]]\nid = "a_league"\n\n[[cohorts]]\nid = "a_league"\n')
    ).toThrow(/Duplicate cohort id/);
    expect(() => parseCohorts('[[cohorts]]\nlabel = "No id"\n')).toThrow();
    expect(() => parseCohorts('cohorts = []\n')).toThrow();
  });
});

describe('Bot archive public projection', () => {
  test('only validated counts reach the static export', () => {
    const rows = parseBotArchive(read('../data/bot_archive.json'));
    expect(rows.length).toBeGreaterThan(0);
    expect(JSON.parse(read('../static/data/bot_archive.json'))).toEqual(rows);
    expect(() =>
      parseBotArchive(JSON.stringify([{ ...rows[0], hf_repo: 'private/bots' }]))
    ).toThrow();
    expect(() =>
      parseBotArchive(JSON.stringify([{ ...rows[0], game: '/Users/private/runs/a1' }]))
    ).toThrow();
    expect(() => parseBotArchive(JSON.stringify([{ ...rows[0], builds: -1 }]))).toThrow();
  });
});

describe('Practice links', () => {
  test('practice destinations distinguish current and historical game versions', () => {
    expect(practiceFor('backgammon')?.href).toBe('/play/backgammon');
    expect(practiceFor('rs_harmonies')?.href).toBe('/play/harmonies');
    expect(practiceFor('rs_dune_native')?.note).toContain('Rust benchmark ruleset');
    expect(practiceFor('rs_dune_imperium')?.note).toContain('historical WASM ruleset');
    expect(practiceFor('tag_virus')).toBeNull();
  });
});

describe('Pending comparison projection', () => {
  test('pending rows are validated and keep unscored builds out of rankings', () => {
    const rows = parsePending(read('../data/pending.json'));
    const fixture = {
      id: 'backgammon',
      game: 'Backgammon (OpenSpiel)',
      model: 'Gemini Helium',
      cohort: 'helium_20261221',
      builds: 1,
      status: 'Archived · awaiting peer evaluation' as const
    };
    expect(parsePending(JSON.stringify([fixture]))).toEqual([fixture]);
    expect(rows.every((row) => row.status === 'Archived · awaiting peer evaluation')).toBe(true);
    expect(JSON.parse(read('../static/data/pending.json'))).toEqual(rows);
    expect(() => parsePending(JSON.stringify([{ ...fixture, hf_rev: 'private' }]))).toThrow();
    expect(() => parsePending(JSON.stringify([{ ...fixture, status: 'Ranked' }]))).toThrow();
  });

  test('an empty pending projection is valid', () => {
    expect(parsePending('[]')).toEqual([]);
  });
});

test('the public projection never embeds the private archive', () => {
  for (const file of [
    'results.csv',
    'combined.csv',
    'matchups.csv',
    'pending.json',
    'bot_archive.json'
  ]) {
    const text = read('../static/data/' + file);
    expect(text).not.toMatch(
      /hf_repo|hf_rev|hf_path|hf_dataset|huggingface\.co|\/Users\/|submission_path|seed_key|run\.json/
    );
  }
});

describe('Agent briefs', () => {
  const manifest = Bun.TOML.parse(read('../../submissions/games.toml')) as Record<
    string,
    { engine: 'openspiel' | 'rust'; native_code?: boolean }
  >;
  const keys = Object.keys(manifest);
  const generated = JSON.parse(read('../src/lib/generated/challenge.json')) as Array<{
    key: string;
    repoUrl: string;
    wallMinutes: number;
    maxCores: number;
    memCapGb: number;
    maxSubmissionMiB: number;
    nativeCode: boolean;
  }>;
  const { limits, conditions } = Bun.TOML.parse(read('../../benchmark/config.toml')) as {
    limits: Record<string, { move_time_s: number; init_time_s: number }>;
    conditions: { training: { budget_seconds: number; max_submission_bytes: number } };
  };
  const { defaults: caps } = Bun.TOML.parse(read('../../benchmark/common/resource_caps.toml')) as {
    defaults: { max_cores: number; mem_cap_gb: number };
  };
  const wallMinutes = Math.round(conditions.training.budget_seconds / 60);
  const maxSubmissionMiB = Math.round(conditions.training.max_submission_bytes / (1024 * 1024));

  test('the release catalog and generated challenge pages stay in sync', () => {
    expect(keys.length).toBeGreaterThanOrEqual(13);
    expect(generated.map((game) => game.key)).toEqual(keys);
  });

  for (const key of keys) {
    test(key + ' redirects to GitHub with benchmark budgets and verification requirements', () => {
      const entry = generated.find((game) => game.key === key)!;
      const brief = read('../static/build/' + key + '.txt');
      expect(read('../static/llms.txt')).toContain('/build/' + key + '.txt');
      expect(read('../static/llms.txt')).toContain('https://github.com/eamag/bgrsibench');
      expect(entry.repoUrl).toBe('https://github.com/eamag/bgrsibench');
      expect(entry.wallMinutes).toBe(wallMinutes);
      expect(entry.maxCores).toBe(caps.max_cores);
      expect(entry.memCapGb).toBe(caps.mem_cap_gb);
      expect(entry.maxSubmissionMiB).toBe(maxSubmissionMiB);
      expect(entry.nativeCode).toBe(Boolean(manifest[key].native_code));
      expect('archive' in entry).toBe(false);
      expect('source' in entry).toBe(false);
      expect(brief).toContain('https://github.com/eamag/bgrsibench');
      expect(brief).not.toContain('.zip');
      expect(brief).not.toContain('beats the random starter');
      expect(brief).toContain('Build the strongest');
      expect(brief).toContain(`${wallMinutes} minutes total`);
      expect(brief).toContain(`${caps.max_cores} CPU cores`);
      expect(brief).toContain(`${caps.mem_cap_gb} GB RAM`);
      expect(brief).toContain(`${maxSubmissionMiB} MiB`);
      expect(brief).toContain(limits[key].move_time_s * 1000 + ' ms per move');
      expect(brief).toContain('dev.log');
      expect(brief).toContain('run.json');
      expect(brief).toContain('NOTES.md');
      expect(brief).toContain('practice.json');
      expect(brief).toContain('runs/local/<agent>/' + key + '/training/a1');
      expect(brief).toContain('--out "$RUN_DIR/.practice/practice.json"');
      expect(brief).toContain('acp.jsonl');
      expect(brief).toContain('--runs-dir runs/preview --dry-run');
      // WASM submission flow
      expect(brief).toContain('Leaderboard submissions are Rust bots compiled to WebAssembly');
      expect(brief).toContain('python -m arena new');
      expect(brief).toContain('python -m arena check');
      expect(brief).toContain('python -m arena spar');
      expect(brief).toContain('python -m arena package');
      expect(brief).toContain('submissions/community/');
      expect(brief).toContain('wasm32-unknown-unknown');
      expect(brief).toContain('benchmark/arena/README.md');
      expect(brief).toContain('submissions/wasm_sdk/src/lib.rs');
      expect(brief).toContain('no CI');
      // Rules file pointer
      if (manifest[key].engine === 'rust') {
        expect(brief).toContain('benchmark/rust_games/');
        expect(brief).toContain('RULES.md');
      } else if (existsSync(new URL(`../../benchmark/rules/${key}.md`, import.meta.url))) {
        expect(brief).toContain(`benchmark/rules/${key}.md`);
      } else {
        expect(brief).not.toContain('benchmark/rules/');
      }
      // Old Hugging Face packaging steps must be gone
      expect(brief).not.toContain('hf upload');
      expect(brief).not.toContain('hf repos');
      expect(brief).not.toContain('manifest.json');
      expect(brief).not.toContain('trace.jsonl.zst');
      expect(brief).not.toContain('trace_summary.json');
      expect(brief).not.toContain('build_sha256');
      expect(brief).not.toMatch(/hf_dataset|huggingface\.co|\/Users\/|seed_key|submission_path/);
    });
  }
});

describe('Game pages', () => {
  const guides = JSON.parse(read('../src/lib/generated/guides.json')) as Record<string, string>;

  test('every current game has a page, a preview image and instructions', () => {
    expect(currentGames.map((g) => g.id)).toEqual(expect.arrayContaining(['chess', 'poker']));
    for (const game of currentGames) {
      expect(catalog.filter((g) => g.id === game.id)).toHaveLength(1);
      expect(existsSync(new URL(`../static/og/${game.id}.jpg`, import.meta.url)), game.id).toBe(
        true
      );
      const guide = guides[game.id];
      expect(guide).toContain('https://github.com/eamag/bgrsibench');
      expect(guide).toContain(`${game.moveMs} ms per move`);
      expect(guide).toContain('harness.play --game ' + game.key);
      expect(guide).not.toMatch(/huggingface\.co|\/Users\/|seed_key|undefined/);
      if (game.rules)
        expect(existsSync(new URL('../../' + game.rules, import.meta.url))).toBe(true);
    }
  });

  test('submission steps appear only where the arena supports the game', () => {
    for (const game of currentGames) {
      const guide = guides[game.id];
      if (game.open) {
        for (const step of ['new', 'check', 'spar', 'package'])
          expect(guide).toContain('.venv/bin/python -m arena ' + step);
        expect(guide).toContain('only when the user asks');
      } else {
        expect(guide).not.toContain('-m arena');
        expect(guide).toContain('does not accept outside bots yet');
      }
    }
  });

  test('standings from the 5×5 board stay off the current Breakthrough page', () => {
    expect(catalog.find((g) => g.id === 'breakthrough')!.canonical.field).toEqual([]);
    expect(catalog.find((g) => g.id === 'breakthrough5')!.canonical.field.length).toBeGreaterThan(
      0
    );
  });
});

describe('BoardGameGeek links', () => {
  const pattern = /^https:\/\/boardgamegeek\.com\/boardgame\/\d+\//;
  const challenges = JSON.parse(read('../src/lib/generated/challenge.json')) as Array<{
    key: string;
    id: string | null;
    bgg: string;
  }>;

  test('every build challenge links to a BoardGameGeek game page', () => {
    for (const game of challenges) expect(game.bgg).toMatch(pattern);
  });

  test('results pages link every real game and mark original games as variants', () => {
    const ids = [...new Set(records.map((r) => r.game_id))];
    for (const id of ids) {
      if (id.startsWith('nv_')) {
        expect(bggLinks[id]).toBeUndefined();
        expect(variantFor(id)).not.toBeNull();
      } else {
        expect(bggLinks[id]).toMatch(pattern);
        expect(variantFor(id)).toBeNull();
      }
    }
    for (const [id, url] of Object.entries(bggLinks)) {
      expect(url).toMatch(pattern);
      expect([...ids, ...challenges.map((g) => g.id)]).toContain(id);
    }
    for (const variant of Object.values(bggVariants)) {
      expect(variant.url).toMatch(pattern);
      expect(variant.parent.length).toBeGreaterThan(0);
      expect(variant.note.length).toBeGreaterThan(0);
    }
  });

  test('build and results catalogs agree on shared games', () => {
    for (const game of challenges) {
      if (game.id && bggLinks[game.id]) expect(bggLinks[game.id]).toBe(game.bgg);
    }
  });
});

describe('Price and strength', () => {
  const csv = read('../data/costs.csv');
  const rows = parseCosts(csv, records);

  test('costs reject private columns, repeated setups and setups without a score', () => {
    const lines = csv.trim().split('\n');
    expect(() => parseCosts(csv.replace('builds', 'path'), records)).toThrow();
    expect(() => parseCosts([...lines, lines[1]].join('\n'), records)).toThrow();
    expect(() => parseCosts(csv.replace(rows[0].model, 'Unknown'), records)).toThrow();
  });

  test('the frontier keeps only setups that nothing cheaper matches', () => {
    const point = (cost: number, score: number) => ({ cost, score });
    const points = [point(3, 50), point(1, 40), point(2, 40), point(1, 30), point(4, 45)];
    expect(frontier(points)).toEqual([point(1, 40), point(3, 50)]);
  });

  test('games count equally and thin averages stay out of the overview', () => {
    const all = costPoints(rows, null);
    expect(all.length).toBeGreaterThan(3);
    expect(all.every((p) => p.games >= minGames)).toBe(true);
    const helium = all.find((p) => p.model === 'Gemini Helium')!;
    const own = rows.filter((r) => r.model === 'Gemini Helium');
    expect(helium.score).toBeCloseTo(own.reduce((sum, r) => sum + r.score, 0) / own.length);
    expect(helium.best).toBe(true);
    expect(all.filter((p) => p.estimated).map((p) => p.model)).toEqual(['Gemini 4 Hydrogen']);
  });
});

describe('Bots built with directions', () => {
  test('scores stay outside the ranking and match their totals', () => {
    const ids = new Set(records.map((r) => r.game_id));
    for (const model of directions.models) {
      expect(records.some((r) => r.model === model.name)).toBe(false);
      expect(records.some((r) => r.model === model.baseline)).toBe(true);
      for (const r of model.results) {
        expect(ids).toContain(r.id);
        for (const [points, matches] of [r.with, ...r.without]) {
          expect(points).toBeLessThanOrEqual(matches);
          expect(matches % r.opponents).toBe(0);
        }
      }
    }
    expect(directions.models.map((m) => +m.score.toFixed(1))).toEqual([62.0, 33.2]);
    expect(directions.models[0].gain).toBeCloseTo(12.9, 1);
  });
});
