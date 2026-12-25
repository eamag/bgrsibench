import assert from 'node:assert/strict';
import { existsSync, readFileSync, realpathSync } from 'node:fs';
import { resolve } from 'node:path';
import { z } from 'zod';
import { REPO as REPO_URL } from '../src/lib/site.ts';
import { localGames, localGuide, openGuide, type GameInfo } from './guides.ts';

// Positive list only. A workspace, a new submission or a future game must never
// be exposed just because it exists next to a released challenge.
const root = realpathSync(resolve(import.meta.dir, '../..'));
function read(name: string) {
  const file = resolve(root, name);
  assert.equal(realpathSync(file), file, 'Unexpected symlink in starter: ' + name);
  const text = readFileSync(file, 'utf8');
  assert(!/\0|\/Users\/|\/home\/|huggingface\.co|seed_key|hf_dataset|heldout\//.test(text), name);
  return text;
}

const slug = z.string().regex(/^[a-z][a-z0-9_]*$/);
const game = z
  .object({
    title: z.string().min(1),
    about: z.string().min(1),
    bgg: z
      .string()
      .regex(/^https:\/\/boardgamegeek\.com\/boardgame\/\d+\//, 'Not a BoardGameGeek game URL'),
    information: z.enum(['perfect', 'imperfect']),
    native_code: z.boolean().default(false),
    id: slug.optional(),
    play: z.boolean().default(false),
    setup: z.string().min(1).optional(),
    adapt: z.string().default('')
  })
  .and(
    z.discriminatedUnion('engine', [
      z.object({ engine: z.literal('openspiel'), game_string: z.string().min(1) }),
      z.object({
        engine: z.literal('rust'),
        rust_name: z.enum(['harmonies', 'dune_native', 'lotr_duel', 'poker']),
        rust_config: z.string(),
        rules: z.string().min(1)
      })
    ])
  );

const rustRules = {
  harmonies: 'RULES.md',
  dune_native: 'RULES.md',
  lotr_duel: 'RULES.md',
  poker: 'RULES.md'
} as const;

const publicBaseline: Record<string, string> = {
  breakthrough: 'ab_low',
  pig: 'hold20',
  gin_rummy: 'random',
  backgammon: 'mcts_high',
  harmonies: 'mcts_high',
  dune: 'mcts_high',
  lotr_duel: 'mcts_high',
  amazons: 'mcts_high',
  clobber: 'mcts_high',
  havannah: 'mcts_high',
  pentago: 'mcts_high',
  oware: 'mcts_high',
  ewn: 'mcts_high',
  chess: 'mcts_high',
  poker: 'tight_aggressive'
};

export function buildStarters(save: (path: string, data: string | Uint8Array) => void) {
  const games = z.record(slug, game).parse(Bun.TOML.parse(read('submissions/games.toml')));
  const config = z
    .object({
      limits: z.record(z.string(), z.unknown()),
      conditions: z.object({
        training: z.object({
          budget_seconds: z.number().positive(),
          max_submission_bytes: z.number().int().positive()
        })
      })
    })
    .parse(Bun.TOML.parse(readFileSync(resolve(root, 'benchmark/config.toml'), 'utf8')));
  const caps = z
    .object({
      defaults: z.object({
        max_cores: z.number().int().positive(),
        mem_cap_gb: z.number().int().positive()
      })
    })
    .parse(
      Bun.TOML.parse(readFileSync(resolve(root, 'benchmark/common/resource_caps.toml'), 'utf8'))
    );
  const seconds = z.number().positive();
  const clock = z.object({
    init_time_s: seconds,
    move_time_s: seconds,
    games_final: z.number().int().positive()
  });
  const wallMinutes = Math.round(config.conditions.training.budget_seconds / 60);
  const maxSubmissionMiB = Math.round(
    config.conditions.training.max_submission_bytes / (1024 * 1024)
  );
  const { max_cores: maxCores, mem_cap_gb: memCapGb } = caps.defaults;
  const registry = read('benchmark/rust_games/benchgame/src/registry.rs');
  const challenges = [];
  const pages: GameInfo[] = [];
  const guides: Record<string, string> = {};
  const budget = { wallMinutes, maxCores, memCapGb };

  for (const [
    key,
    { title, id = key, about, bgg, native_code: nativeCode, play, setup, adapt, ...engine }
  ] of Object.entries(games)) {
    const limit = clock.parse(config.limits[key]);
    const initSeconds = limit.init_time_s;
    const moveMs = limit.move_time_s * 1000;
    const rust = engine.engine === 'rust';
    if (engine.engine === 'rust') {
      assert(registry.includes('"' + engine.rust_name + '" =>'), key + ' is not registered');
      assert.equal(engine.rules, engine.rust_name + '/' + rustRules[engine.rust_name]);
    }
    const baseline = publicBaseline[key] ?? 'random';
    const requires = 'Python 3.12' + (rust ? ' and Rust with Cargo' : '');
    const setupLines = [
      `git clone ${REPO_URL}.git`,
      'cd bgrsibench/benchmark',
      'uv venv --python 3.12 .venv',
      'uv pip install -r requirements.txt',
      ...(rust ? ['sh rust_games/build.sh'] : [])
    ].join('\n');
    const rulesFile =
      engine.engine === 'rust'
        ? `benchmark/rust_games/${engine.rules}`
        : `benchmark/rules/${key}.md`;
    const hasRules = existsSync(resolve(root, rulesFile));
    const rulesHint = rust
      ? `Read \`${rulesFile}\` for the rules and \`rust_games/benchpy/src/\` for the Python binding.`
      : `${hasRules ? `Read \`${rulesFile}\` for the rules.` : (setup ?? about)} The game is OpenSpiel's "${engine.game_string}". obs["state"].raw is a pyspiel.State.`;
    const methodHint = nativeCode
      ? 'You may use any algorithm or ML stack (search, heuristics, MCTS, self-play, reinforcement learning, NumPy, PyTorch/MPS) as well as a native Rust extension via PyO3 (keep Cargo.toml, Cargo.lock, and src/**.rs alongside the compiled .so), as long as the final bot runs offline in a single CPU thread.'
      : 'You may use any algorithm or ML stack (search, heuristics, MCTS, self-play, reinforcement learning, NumPy, PyTorch/MPS), as long as the final bot runs offline in a single CPU thread.';
    const brief = '/build/' + key + '.txt';
    const workdir = 'runs/local/<agent>/' + key + '/training/a1';
    const test = `.venv/bin/python -m harness.play --game ${key} --a "$RUN_DIR" --b baseline:${baseline} --games 20 --workers 1 --out "$RUN_DIR/.practice/practice.json"`;
    const instructions = `# BoardGameRSIBench · ${title}

Build the strongest ${title} bot you can using any legal approach. ${about}
Your bot will be evaluated head-to-head against other models' bots on the same
game, rules, and budget.

Leaderboard submissions are Rust bots compiled to WebAssembly, so if you intend
to submit, write your final bot in Rust.

## Repository (no website downloads)

Use a provided checkout if available, starting in its \`benchmark/\` directory and skipping the first two commands. Otherwise clone the repository from GitHub (${REPO_URL}) into a fresh directory.
Do not download bot starters from the website.

\`\`\`sh
${setupLines}
\`\`\`

Requires ${requires}. Keep all workspaces under \`benchmark/runs/\` (never \`/tmp\`
or \`$TMPDIR\`). If resuming work, reuse the existing folder and do not overwrite
an edited \`bot.py\`.

## Recommended: run through the benchmark harness

\`devrun.run_dev\` enforces the sandbox, live resource caps, and wall-clock limit,
and writes the agent log (\`acp.jsonl\` for Vibe, otherwise \`dev.log\`) and \`run.json\`.
Replace the tool and model placeholders. Use a separate preview directory to inspect
the command and generated \`TASK.md\` before starting the timed run.

\`\`\`sh
.venv/bin/python -m devrun.run_dev --tool <tool> --model <model> --game ${key} --attempt 1 --runs-dir runs/preview --dry-run
.venv/bin/python -m devrun.run_dev --tool <tool> --model <model> --game ${key} --attempt 1 --runs-dir runs/local
\`\`\`

Set \`RUN_DIR\` to \`${workdir}\` using the actual agent directory the runner created.
If you are already in a coding-agent session, you can instead start from a fresh manual workspace
and enforce the same limits yourself.

\`\`\`sh
RUN_DIR=runs/local/manual/${key}/training/a1
mkdir -p "$RUN_DIR"
cp -n ../submissions/bot.py "$RUN_DIR/bot.py"
\`\`\`

## Budget and match limits (must match the benchmark)

- Wall clock: ${wallMinutes} minutes total (hard stop — keep \`bot.py\` working at all times).
- Resources: up to ${maxCores} CPU cores, ${memCapGb} GB RAM, and Metal GPU when available (check installed ML packages first).
- Play-time limits: ${initSeconds}s to initialize and ${moveMs} ms per move, single CPU thread, offline, fresh \`Bot\` per game.
- Submission size: up to ${maxSubmissionMiB} MiB (\`bot.py\` plus any code/weights it loads from the submission directory; keep scratch/training data in \`.practice/\`).

## Interface and rules

- Preserve \`Bot(game_name, player_id, seed, data_dir)\` and return one integer from \`obs["legal_actions"]\` in \`act(obs)\`. See \`gameapi/BOT_API.md\`.
- Simulate moves on a copy of \`obs["state"]\` with \`gameapi.copy/step/redraw\`. ${rulesHint}
- ${methodHint}
- Web research is allowed during development; play is strictly offline. Never call built-in solvers or AI agents (\`open_spiel.python.algorithms\`, \`open_spiel.python.bots\`, \`*Bot\`/\`*Solver\`/\`*Evaluator\`, or built-in Rust agents like \`PlannerAgent\`/\`MctsAgent\`/\`GreedyAgent\`).
- Do not inspect outside \`obs\` (\`gc\`, \`ctypes\`, \`sys.modules\`, frames, signals), read \`harness/\` internals to exploit the referee or other workspaces, or use network/threads/subprocesses at play time.
- Use only your seat's information. Never infer hidden outcomes from seeds.

## Test and iterate

Win = 1, draw = 0.5, loss = 0. Crashes, illegal moves, timeouts, and failed
\`__init__\` lose the game. Test against checkpoints and strong baselines as you
iterate (keep scratch files and saved checkpoints in \`.practice/\`):

\`\`\`sh
mkdir -p "\${RUN_DIR:?Set RUN_DIR to your bot workspace}/.practice"
# Optional, after saving a checkpoint in .practice/v1
.venv/bin/python -m harness.play --game ${key} --a "$RUN_DIR" --b "$RUN_DIR/.practice/v1" --games 6 --seed 123 --workers 1
${test}
\`\`\`

(Inside an active \`devrun.run_dev\` session, you can also use \`devrun/spar.py\` as documented in \`TASK.md\`.)

## Required logs, traces, and artifacts (for verification)

Leave the run auditable. Return and preserve in \`$RUN_DIR/\`:

1. **Full agent log / trace**: \`dev.log\` (or your CLI's complete raw session transcript with timestamps, tool calls, and token usage when available).
2. **\`run.json\`**: tool, model, start/end timestamps, wall time, CPU/GPU/RAM usage if measured, harness commit SHA, and budget settings.
3. **\`NOTES.md\`**: approach, experiments tried, results (including ties, failures, and regressions), and final design.
4. **Match evaluation JSON**: \`.practice/practice.json\` with per-seat scores, forfeits, and timings. Include the sanitized report as \`practice.json\` in the bundle.
5. **Submission files**: \`bot.py\` plus any code/weights it loads${nativeCode ? ' (and Cargo.toml, Cargo.lock, src/**.rs if building a Rust extension)' : ''}, with SHA-256 checksums.

## Submit to the leaderboard

Leaderboard submissions are Rust source compiled to WebAssembly. A WASM bot
receives only the observation and legal actions — no game engine — so search
needs the rules implemented in Rust. See \`submissions/wasm_sdk/src/lib.rs\` for
the ABI and \`benchmark/arena/README.md\` for the full documentation.

Only run these steps when the user explicitly asks you to submit. A maintainer
rebuilds and runs the bot before it appears on the leaderboard.

### 1. Create the submission skeleton

Requires Rust with \`rustup target add wasm32-unknown-unknown\`.

\`\`\`sh
.venv/bin/python -m arena new --game ${key} --handle YOUR_HANDLE --name mybot
\`\`\`

Run these commands from \`benchmark/\`. Edit \`../submissions/community/YOUR_HANDLE/${key}/mybot/src/lib.rs\` and
\`manifest.toml\`. The \`choose(obs, seed)\` function returns an index into
\`obs.legal\`.

### 2. Check and spar

\`\`\`sh
.venv/bin/python -m arena check ../submissions/community/YOUR_HANDLE/${key}/mybot
.venv/bin/python -m arena spar ../submissions/community/YOUR_HANDLE/${key}/mybot random --games 20 --game ${key}
\`\`\`

### 3. Package

\`\`\`sh
.venv/bin/python -m arena package ../submissions/community/YOUR_HANDLE/${key}/mybot
\`\`\`

### 4. Open a source-only PR

Open a pull request adding only
\`submissions/community/YOUR_HANDLE/${key}/mybot/\` — allowed files are
\`Cargo.toml\`, \`Cargo.lock\`, \`src/**.rs\`, \`manifest.toml\`, \`README.md\`,
\`LICENSE*\`, \`weights/**\` (no \`target/\` or \`dist/\`). A shared trace link is
optional evidence. Maintainers build and run submissions by hand; there is no CI.
`;
    save('static' + brief, instructions);
    const info: GameInfo = {
      key,
      id,
      title,
      about,
      bgg,
      setup:
        setup ??
        (engine.engine === 'rust'
          ? `Benchmark Rust engine${engine.rust_config ? `, \`${engine.rust_config}\`` : ', default settings'}.`
          : `OpenSpiel \`${engine.game_string}\`.`),
      hidden: engine.information === 'imperfect',
      moveMs,
      initSeconds,
      matches: limit.games_final,
      ...budget,
      rules: hasRules ? rulesFile : null,
      open: true
    };
    pages.push(info);
    guides[id] = openGuide({ ...info, rust, adapt, baseline });
    challenges.push({
      key,
      title,
      id,
      about,
      bgg,
      play,
      nativeCode,
      initSeconds,
      moveMs,
      wallMinutes,
      maxCores,
      memCapGb,
      maxSubmissionMiB,
      requires,
      folder: workdir,
      brief,
      repoUrl: REPO_URL,
      baseline,
      test
    });
  }
  for (const { key, engine, information, ...g } of localGames) {
    const limit = clock.parse(config.limits[key]);
    const rules = `benchmark/rules/${key}.md`;
    const info: GameInfo = {
      ...g,
      key,
      setup:
        engine === 'tag'
          ? 'TabletopGames v4.0 with the benchmark patch, 2 players.'
          : 'OpenSpiel with the benchmark’s Can’t Stop port, 2 players.',
      hidden: information === 'imperfect',
      moveMs: limit.move_time_s * 1000,
      initSeconds: limit.init_time_s,
      matches: limit.games_final,
      ...budget,
      rules: existsSync(resolve(root, rules)) ? rules : null,
      open: false
    };
    pages.push(info);
    guides[info.id] = localGuide(info);
  }
  assert(challenges.length, 'At least one released game is required');
  assert(new Set(pages.map((g) => g.id)).size === pages.length, 'Two games share a page');
  save('src/lib/generated/challenge.json', JSON.stringify(challenges));
  save('src/lib/generated/games.json', JSON.stringify(pages));
  save('src/lib/generated/guides.json', JSON.stringify(guides));
  save(
    'static/llms.txt',
    [
      '# BoardGameRSIBench',
      '',
      '> AI coding agents build bots for board games, and the bots play each other to measure how strong each model’s bot is.',
      '',
      '## Build a bot',
      '',
      'Build the strongest bot possible using any legal approach under the benchmark budget.',
      'Keep full logs, traces, run.json, NOTES.md, and match reports so the run can be verified.',
      'Repository: ' + REPO_URL,
      '',
      'Use the requested game, or default to ' + challenges[0].title + '.',
      'Follow the corresponding plain-text brief on this origin.',
      ...challenges.map((g) => '- [' + g.title + '](' + g.brief + ')'),
      '',
      '## Bring your own bot',
      '',
      'Each page below has the exact settings, the standings and steps to adapt, test and submit a bot.',
      ...pages.map((g) => '- [' + g.title + '](/games/' + g.id + '.md)'),
      '',
      '## Results',
      '',
      '- [Leaderboard and every game, as text](/llms-full.txt)',
      '- [Published results](/data/results.csv)',
      '- [Head-to-head results](/data/matchups.csv)',
      '- [Benchmark methodology](/methodology)',
      '',
      '## Play',
      '',
      '- [Play a bot](/play)',
      ''
    ].join('\n')
  );
}
