# Run the benchmark

For a quick bot challenge use [the website](../dashboard/README.md). The full runner uses macOS Seatbelt and resource accounting. On Linux, run it inside [one container](container/README.md). Run the following commands from this directory, outside shared temporary directories. Start with Python 3.12 and uv.

```sh
uv venv --python 3.12 .venv
uv pip install -r requirements.txt
.venv/bin/python -m harness.play --game backgammon \
  --a ../submissions --b baseline:random \
  --games 2 --workers 1 --out results/demo.json
```

This plays both seats without invoking an AI model. The [Bot API](gameapi/BOT_API.md) defines the player interface. Each player gets a fresh bot and a view of its own seat. A win is worth 1 point, a draw 0.5. A crash, illegal action or timeout forfeits the game. A referee failure invalidates the run.

## Run a coding agent

```sh
.venv/bin/python -m devrun.run_dev --tool claude --model sonnet \
  --game backgammon --attempt 1 --dry-run
```

This prints the launch command. To also prepare a task and starter without calling a model, add `--runs-dir runs/preview` and inspect the generated `TASK.md`. Removing `--dry-run` launches your configured CLI and can consume model credits. The current [default budget](config.toml) is one hour, [six CPU cores and 16 GB RAM](common/resource_caps.toml), with Metal available. Token usage is metered. Install any optional training libraries in the benchmark environment first. [run_matrix.py](devrun/run_matrix.py) runs multiple builds from [an agent list](devrun/agents.example.toml).

The scored bot is a WASM module in the [arena format](arena/README.md), so every new bot can be played in a browser. This needs Rust with the `wasm32-unknown-unknown` target; the bot is in the workspace under `wasm/agent/<game>/bot/`. Games missing from `submissions/games.toml` (the TabletopGames ones and Can't Stop) stay Python, because the arena does not support them. `--no-wasm` builds a Python bot for the other games too. Do not mix the two kinds in one league: their compute and memory limits differ.

Keep local workspaces in `runs/`. The referee generates a local seed key on first use in `~/.config/boardgamersibench/seed.key`. Preserve the same key, match settings, builds and engine versions to repeat a schedule. Keep the key and per-run files private.

## Score a league

With two or more agents in `runs/<agent>/<game>/training/a1/`, run the scorer directly. For a small offline example, use the shared starter and a random baseline with a separate output directory.

```sh
mkdir -p runs/demo/peers/starter/a1 runs/demo/peers/random/a1 runs/demo/empty
cp ../submissions/bot.py runs/demo/peers/starter/a1/
cp devrun/starters/openspiel.py runs/demo/peers/random/a1/bot.py
.venv/bin/python -m harness.score_bots --game backgammon \
  --runs-dir runs/demo/empty --extra-bots runs/demo/peers \
  --games-per-pair 2 --workers 1 --output-dir results/demo
.venv/bin/python -m harness.peer_stats results/demo/scores_backgammon.json
```

Two games check the setup. Omit `--games-per-pair` for the frozen game count. Omit the two directory flags to score your agent runs. The scorer records build hashes, pair totals and failures. [Peer statistics](harness/peer_stats.py) aggregate results across distinct agents and resample builds and games to estimate uncertainty. [The website](../dashboard/src/lib/combined.ts) pools points within each chosen game and averages the game percentages with equal weight. Its published inputs are reviewed separately. The optional [league report](harness/leaderboard.py) also fits Bradley–Terry ratings.

## Game engines

[The catalog](harness/config.py) contains 23 games. Install only the engines you need.

- Ten OpenSpiel games including Backgammon use the wheel in the base environment.
- [Harmonies, Dune and Duel](rust_games/README.md) need Rust and Cargo. Run `sh rust_games/build.sh` after installing the Python requirements. Rebuild the referee and Python bindings together after rules changes.
- [Can't Stop](openspiel_ports/cant_stop/README.md) adds a native port to OpenSpiel. Install CMake and the upstream compiler prerequisites, then build the pinned binding.

```sh
git clone https://github.com/google-deepmind/open_spiel.git
git -C open_spiel checkout 3c5361621d8b0fc05fc0456604d8fada7096a2cb
bash openspiel_ports/build.sh
```

The nine TabletopGames titles require Java 21 and Maven. Set `JAVA_HOME` to the JDK. The [patch](tag_games/engine.patch) adds the expected simulation and seat-copy operations to upstream v4.0. Keep the checkout for the agent's read-only Java rules.

```sh
git clone --branch v4.0 --depth 1 https://github.com/GAIGResearch/TabletopGames.git
git -C TabletopGames apply ../tag_games/engine.patch
(cd TabletopGames && mvn -DskipTests package)
mkdir -p PyTAG/pytag/jars
cp TabletopGames/target/TAG-pytag.jar PyTAG/pytag/jars/TAG.jar
```

Known issue: in v4.0, a Sushi Go chopsticks play whose second card sits before the first in the hand reveals the wrong card. Upstream fixed this later (`ac69edbc1`). Published Sushi Go scores were played with this behaviour, so the engine stays as it is until Sushi Go is rescored.

## Community bots

Submissions are Rust compiled to WebAssembly. [The arena guide](arena/README.md) covers writing, checking and scoring one. The rules each engine plays are in [rules](rules/README.md).

## Tests

Run `.venv/bin/python -m unittest discover`. TAG checks need the optional JAR, and the Metal compute checks need PyTorch with MPS support. Use `cargo test --manifest-path rust_games/Cargo.toml --locked --workspace --exclude benchpy` for the native rules tests.
