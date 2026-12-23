# Community bot arena

Submit a board-game bot as Rust source. It is compiled to WebAssembly and runs in a wasmtime host with hard
limits, so submitted code never runs natively on the machine that scores it.

## Submit a bot

Needs Rust with `rustup target add wasm32-unknown-unknown`, and `pip install -r benchmark/requirements.txt`.

```sh
cd benchmark
python -m arena new --game clobber --handle YOUR_HANDLE --name mybot
# edit ../submissions/community/YOUR_HANDLE/clobber/mybot/src/lib.rs and manifest.toml
python -m arena check ../submissions/community/YOUR_HANDLE/clobber/mybot
python -m arena spar ../submissions/community/YOUR_HANDLE/clobber/mybot \
                     ../submissions/community/_template/clobber/alphabeta --games 20 --swap-seats
python -m arena package ../submissions/community/YOUR_HANDLE/clobber/mybot
```

Working examples: `submissions/community/_template/{clobber,breakthrough}/alphabeta/`.
A pull request holds only one handle's directory, without `target/` or `dist/`. Allowed files: `Cargo.toml`,
`Cargo.lock`, `src/**.rs`, `manifest.toml`, `README.md`, `LICENSE*`, `weights/**`.

`spar` takes submission directories (rebuilt first), `.wasm` files or `random`; pass `--game` when neither
side is a directory.

## Writing the policy

`fn choose(obs: &Observation, seed: u64) -> usize` returns an **index** into `obs.legal`.
The ABI and observation encoding are documented in `submissions/wasm_sdk/src/lib.rs`.

- `obs.state` is the engine's observation string (OpenSpiel games) or the seat view as JSON (Rust games).
  In imperfect-information Rust games the hidden parts of that JSON are a random guess, not the truth.
- There is no clock. Pace search with `fuel_left()` and leave a margin. Fuel is deterministic.
- One instance lives for one game. Statics carry over between your moves, never between games.
- Weights go in `weights/` and are embedded with `include_bytes!("../weights/net.bin")`.

## Games

All games in `submissions/games.toml` (OpenSpiel and Rust engines). Rust games need the engine built
(`rust_games/build.sh`). **TAG games are not supported**: their seat views are serialized Java objects.

## Manifest

`slug` (the bot directory), `version`, `contributor` (the handle directory), `game`, `rules_digest`,
`interface_version` (1), `entry_point` (`src/lib.rs`), `source_license`, `weight_license` (`none` without
weights), `method`, `resource_mode` (`heuristics`: 200 KB of src/ and weights/; `training`: 20 MB),
optional `parent_digest`, and `[built_with]` `model` and `tool`. `new` fills in the digest.

## Limits

| What | Limit |
| --- | --- |
| Time per move and at init | `config.toml` `move_time_s` / `init_time_s`, enforced by epoch interruption |
| Fuel per call | 1,000,000,000 per second of that limit |
| Linear memory | 256 MiB, declared maximum required |
| Tables / instances / memories | 20,000 elements / 1 / 1 |
| Wasm stack | 1 MiB |
| Module / code section / one function / functions | 24 MiB / 4 MiB / 256 KiB / 20,000 |
| Imports | `arena.fuel_left` only. No WASI. |

Failures forfeit the game, as for any bot: a trap or bad pointer is `crash`, running out of fuel or time is
`timeout`, an index outside the legal list is `illegal_action`.

## What is checked

- **Build** (`build_submission.sh`, POSIX sh and cargo, offline): no `build.rs`, cargo config, toolchain
  override or symlink; every line of `Cargo.toml` is on a whitelist, with the SDK as the only dependency;
  `Cargo.lock` lists only the bot and the SDK; no `include!`, `env!`, `#[path]`, inline assembly or native
  linking; `include_bytes!`/`include_str!` take a literal path inside the submission. After compiling, rustc's
  dep-info is audited: an input outside the submission and the SDK, or an environment read, fails the build.
- **check**: files and sizes as the PR check, manifest, build, module size, imports, exports, memory bounds,
  compile time; decisions on sampled positions (legal, no trap, in time); identical actions from identical
  inputs; identical inputs and actions for states that differ only in hidden information (imperfect
  information games); full games against a random player.
- **package**: the same checks, written with digests, latency p50/p95, failures and one replay to
  `dist/review-bundle.json`.

## What is not checked

- Strength, originality, licences and the `[built_with]` claim. A reviewer reads the source.
- The referee in `play.py` is for checking. Its seeds are public and it scores nothing.
- The private-information check covers what the host serializes. It trusts the engine's observation strings
  and resampled seat views to hold only what the seat may see.
- Compiling is not sandboxed by this script. It runs no submitted code (no build scripts or proc-macros), but
  a hostile source can make rustc use much time or memory. There is no CI: build a stranger's bot in the
  offline container below.
- The source screen is textual. Includes and `env!` that slip past it are caught by the dep-info audit;
  native `#[link]` attributes disguised with comments are not in dep-info.
- Timeouts depend on the machine when a bot spends nearly all its fuel on slow instructions (measured 1 to
  12 Gfuel/s). Actions do not.
- wasmtime is the security boundary. Keep the pinned version patched.

## Score a submission (maintainers)

Nothing is scored automatically. Read the source, build it offline, then score the module you built (never one
that came with the submission). Run from the repository root (the directory holding `benchmark/` and
`submissions/`). The image needs the network once; the build has none and can write only `target/` and `dist/`.

```sh
printf 'FROM rust:1-slim\nRUN rustup target add wasm32-unknown-unknown\n' | docker build -t arena-build -
BOT=submissions/community/HANDLE/GAME/NAME
rm -rf "$BOT/target" "$BOT/dist" && mkdir "$BOT/target" "$BOT/dist"
docker run --rm --network none --read-only --tmpfs /tmp --memory 4g --cpus 4 --pids-limit 512 \
  --cap-drop ALL --security-opt no-new-privileges --user "$(id -u):$(id -g)" -e HOME=/tmp \
  -v "$PWD":/repo:ro -v "$PWD/$BOT/target":/repo/$BOT/target -v "$PWD/$BOT/dist":/repo/$BOT/dist \
  arena-build sh /repo/benchmark/arena/build_submission.sh /repo/$BOT
```

Do not run `arena check`, `spar` or `package` on an unreviewed bot outside such a container: they rebuild it
on your machine. Then score the built module under the referee (bots are sandboxed as in any league):

```sh
cd benchmark
# against the game's baselines only (the empty --runs-dir keeps local agent builds out)
python -m harness.score_bots --game GAME --submission ../$BOT --anchors random mcts_low \
    --runs-dir runs/_community/empty --output-dir runs/_community/HANDLE-NAME
# against the league as well: the builds under runs/, playing only the new bot's pairings
python -m harness.score_bots --game GAME --submission ../$BOT --anchors random mcts_low \
    --focus-agent community_HANDLE_NAME --output-dir runs/_community/HANDLE-NAME
```

- `--anchors` takes the game's registered baselines (`harness/baselines/__init__.py`); a wrong name prints the list.
- The result is `scores_GAME.json` / `.md` in `--output-dir`; the bot is listed as `community/HANDLE/NAME`.
  Always pass `--output-dir`, or the run replaces `results/scores_GAME.json`.
- `--submission` repeats, to score several bots against each other. `--reuse-league PATH` reuses finished
  bot-against-bot pairings of an earlier score file (same module bytes and `--games-per-pair`; baseline
  pairings are replayed). Toolchains differ in
  the bytes they emit, so keep the module you scored.
- The score file records the referee's `isolation`. Sandboxed and unsandboxed results are never mixed.
- WASM bots need the default bot-process referee (not `BENCH_BOT_PROCESS=0` or `BENCH_RUST_REFEREE=0`).

## Running under the referee

`python -m arena.bot_host [bot.wasm] ...` (or `arena/bot_host.py` as a script) speaks the protocol of
`harness/bot_host.py` in all modes. A spec that is not a WASM bot is passed to the harness host.
A directory with `manifest.toml` and `Cargo.toml` is always run as WASM.

Tests: `python -m unittest arena.test_arena -v` (skips what the machine lacks).
