

## Also required: a WASM build of your bot

The WASM bot is the deliverable that gets published and played in the browser. **A run without a working WASM bot is incomplete**, so get a simple working one first, then improve it. `bot.py` above is optional in this run: spend your time on the WASM bot.

- Source: `{{ wasm_dir }}/src/lib.rs` (the skeleton moves at random). Rust only, no crates.io dependencies, only `arena-sdk`. Read `{{ sdk_dir }}/src/lib.rs`: it documents the observation and the limits.
- **Read `{{ workspace_dir }}/wasm/observation_samples.txt`**: real values of `obs.state`, `obs.history`, `obs.legal` and `obs.names` for this game. Parse exactly that format. Never panic on input you did not expect: fall back to a legal index.
- No clock, files or network inside WASM. Pace search with `arena_sdk::fuel_left()`; a move over {{ move_time_s }} s of real time forfeits, so keep a wide margin (the browser may be slower than this machine).
- Tables and weights go under `src/` via `include_bytes!`; keep the whole submission under 200 KB unless you train (20 MB).
- Build and check (builds the `.wasm` into `{{ wasm_dir }}/dist/`, then plays test games):
  `{{ python_bin }} -m arena check {{ wasm_dir }}`
- Play strength, against the random mover or an earlier copy of your own `.wasm`:
  `{{ python_bin }} -m arena spar {{ wasm_dir }}/dist/bot.wasm random --games 20 --game {{ game }}`

Finish with a passing `arena check`. Leave the final `.wasm` in `{{ wasm_dir }}/dist/`.
