

## Your submission is a WASM bot, not `bot.py`

**Only `{{ wasm_dir }}/dist/bot.wasm` is scored and published on the website, where people play against it.** This section overrides everything above about `bot.py`, native extensions and what to submit. `bot.py` never plays in the league; use Python as you like for experiments, self-play and training. A random mover is already built, so there is always a valid entry: get a simple bot working first, then improve it.

- Source: `{{ wasm_dir }}/src/lib.rs` (the skeleton moves at random). Rust only, no crates.io dependencies, only `arena-sdk`. Read `{{ sdk_dir }}/src/lib.rs`: it documents the observation and the limits.
- **Read `{{ workspace_dir }}/wasm/observation_samples.txt`**: real values of `obs.state`, `obs.history`, `obs.legal` and `obs.names` for this game. Parse exactly that format. Never panic on input you did not expect: fall back to a legal index.
- There is no game engine inside WASM. If your bot searches, write the rules it needs in Rust and test them against the real engine from Python.
- Limits per move: {{ '{:,}'.format((move_time_s * 1000000000) | int) }} fuel (about one unit per WASM instruction), {{ move_time_s }} s and 256 MiB of memory.
- No clock, files or network inside WASM. Pace search with `arena_sdk::fuel_left()`; a move over {{ move_time_s }} s of real time forfeits, so keep a wide margin (the browser may be slower than this machine).
- Tables and weights go under `src/` via `include_bytes!`; keep the whole submission under 200 KB unless you train (20 MB).
- Build and check (builds the `.wasm` into `{{ wasm_dir }}/dist/`, then plays test games):
  `{{ python_bin }} -m arena check {{ wasm_dir }}`
- Play strength, against the random mover or an earlier copy of your own `.wasm`:
  `{{ python_bin }} -m arena spar {{ wasm_dir }}/dist/bot.wasm random --games 20 --game {{ game }}`

Finish with a passing `arena check`: it rebuilds `dist/bot.wasm` from your final source.
