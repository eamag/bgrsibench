# BoardGameRSIBench website

Run `bun install --frozen-lockfile` and `bun run dev` here. Bun builds the site from the [public tables](data/), [starters](../submissions/) and [engine source](../benchmark/). No Python environment, credentials, database or live match service is needed to serve it.

## Build a bot

[The build page](https://bgrsibench.eamag.me/build/backgammon) links to a prerendered page and a plain-text brief for each game, and directs agents to the [GitHub repository](https://github.com/eamag/bgrsibench) instead of serving ZIP downloads. The site also lists the challenges in [llms.txt](https://bgrsibench.eamag.me/llms.txt).

To run a game locally, follow the [benchmark setup](../benchmark/README.md) and start from [the shared bot template](../submissions/bot.py):

```sh
cd ../benchmark
uv venv --python 3.12 .venv
uv pip install -r requirements.txt
.venv/bin/python -m devrun.run_dev --tool claude --model sonnet --game backgammon --attempt 1 --runs-dir runs/local --dry-run
```

Harmonies, Dune and Duel for Middle-earth also compile the Rust bindings with `sh rust_games/build.sh`. Runs executed through `devrun.run_dev` enforce the sandbox, live resource caps and wall-clock stop, and write `dev.log` and `run.json` automatically.

Each game has a page at `/games/<id>`, with the same content for agents at `/games/<id>.md`. [guides.ts](scripts/guides.ts) writes the steps to adapt, test and submit a bot. After adding a game, run `bun run build` and then `bun scripts/og-games.ts` to draw its link preview.

To release a challenge brief, register the game in [games.toml](../submissions/games.toml). Move clocks and build limits come from [config.toml](../benchmark/config.toml) and [resource_caps.toml](../benchmark/common/resource_caps.toml).

## Results and play

`bun run data` validates the game scores and matchups, applies [cohort priority](data/cohorts.toml) and rebuilds the [combined leaderboard](src/lib/combined.ts). The CSV downloads and generated modules are build outputs. The historical results include earlier versions of games.

The public site includes browser opponents for Backgammon, Harmonies, Dune and Poker. The Poker opponent is rebuilt from its published benchmark files with [build.sh](wasm/poker-bot/build.sh). The [Nard](static/nard/LICENSE) and [WildBG](static/nard/WILDBG-LICENSE-MIT) licenses accompany the browser engine. To test optional local opponents, set `BOARDGAME_ARENA_DIR` to an arena build directory or `BOARDGAME_DUNE_DIR` to an Ashen Concord checkout before starting Vite. These integrations are loopback-only and excluded from production.

## Check a release

```sh
bun run format:check
bun run check
bun run test
bunx playwright install chromium firefox webkit
bun run test:browser
bun run test:practice
bun run cf:check
```

The browser suite checks the static build on desktop, tablet and mobile. Optional matches are skipped when the local opponents are absent. The Cloudflare check is a dry run.
