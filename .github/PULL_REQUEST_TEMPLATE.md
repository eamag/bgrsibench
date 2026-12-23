## What changed?

Describe the game, page or benchmark behavior affected and why.

## How did you check it?

Include the commands you ran. For scoring changes, explain the effect on recorded results, including forfeits.

- [ ] I left out credentials, private evaluation data, agent logs and run workspaces.
- [ ] I included attribution for any new third-party code or assets.

---

## Community bot submission checklist

If this PR adds or updates a bot under `submissions/community/<handle>/<game>/<bot>/`, complete every item below. Nothing runs automatically: a maintainer reads the source, builds it and scores it by hand.

### 1. Create and check locally

```sh
cd benchmark
python -m arena new --game <game> --handle <handle> --name <bot>
python -m arena check ../submissions/community/<handle>/<game>/<bot>
python -m arena spar ../submissions/community/<handle>/<game>/<bot> random --games 20 --game <game>
python -m arena package ../submissions/community/<handle>/<game>/<bot>
```

### 2. Directory layout

Your submission lives at `submissions/community/<handle>/<game>/<bot>/` and contains only:

| File | Required | Notes |
|------|----------|-------|
| `Cargo.toml` | yes | Rust package manifest |
| `Cargo.lock` | yes | Pinned dependency versions (`cargo fetch --locked` must succeed) |
| `manifest.toml` | yes | Bot metadata (game, model, resource mode, etc.) |
| `src/**/*.rs` | yes | Rust source files |
| `README.md` | no | Describe your approach |
| `LICENSE*` | no | License for your code and weights |
| `weights/**` | no | Model weights |

**Size:** `src/` and `weights/` together are at most 200 KB (`resource_mode = "heuristics"`) or 20 MB (`training`).

**Forbidden:** `build.rs`, `.cargo/` config, `rust-toolchain*` overrides, symlinks, executable bits, paths containing `..`, and any file not listed above.

### 3. License

- [ ] My code is licensed under an OSI-approved license (include a `LICENSE*` file).
- [ ] Any weights are licensed for redistribution (include the terms in `README.md` or `LICENSE*`).
- [ ] I have attribution for any third-party code, data, or assets.

### 4. Model and tool

- **Game:** `<game-id>` (must exist in `submissions/games.toml`)
- **Model / tool / config:** `<model>` / `<tool>` / `<thinking level>`
- **Budget and resources:** `wall_s=`, `cpu_s=`, `gpu_s=`, `peak_mem_gb=`

### 5. Final checks

- [ ] `cargo fetch --locked` succeeds.
- [ ] `python -m arena check` passes with no errors.
- [ ] No credentials, API keys, tokens or local machine paths in any file.
- [ ] One handle per PR: this PR only touches `submissions/community/<your-handle>/`.
