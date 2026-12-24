# Running in a container (Linux)

macOS uses Seatbelt and needs none of this. On Linux the whole run happens inside one Docker or
Podman container, and the runner refuses to start anywhere else.

## Build

From `benchmark/`:

```sh
docker build -f container/Dockerfile.agent --build-arg BENCH_UID="$(id -u)" \
  -t bgrsibench-agent:latest .
```

`podman build` takes the same arguments. The image has Python 3.12 with `requirements.txt`, Rust
(with `wasm32-unknown-unknown`), Node.js 24, Java 21, Maven, git and a C/C++ toolchain. It holds
no code or credentials.

Agent CLIs are not included. Add npm packages with a build argument:

```sh
  --build-arg AGENT_CLIS="@anthropic-ai/claude-code @openai/codex @earendil-works/pi-coding-agent"
```

(`claude`, `codex` and `pi`.) For a CLI that is not an npm package, extend the Dockerfile.

## Run

`run.sh` starts the command in `benchmark/` (or in your current directory when it is below it):

```sh
export ANTHROPIC_API_KEY=...
sh benchmark/container/run.sh python devrun/run_dev.py --tool claude --model sonnet \
  --game backgammon --attempt 1
sh benchmark/container/run.sh python -m harness.play --game backgammon \
  --a ../submissions --b baseline:random --games 2 --workers 1 --out results/demo.json
```

Each call is a fresh container. Inside it `benchmark/.venv` is a temporary environment over the
image's Python, so game engines installed into it last for that one call. Build and use them
together:

```sh
# Harmonies, Dune, Duel (incremental after the first time)
sh benchmark/container/run.sh sh -c 'sh rust_games/build.sh && python devrun/run_dev.py ...'
# Can't Stop (clone open_spiel first, see ../README.md; the first build takes a while)
sh benchmark/container/run.sh sh -c 'bash openspiel_ports/build.sh && python -m harness.play ...'
```

The TabletopGames titles need `PyTAG/pytag/jars/TAG.jar` in the repository, built as in
[the benchmark README](../README.md).

## What it protects

It protects **your machine** from code the agent writes and runs:

- only this repository is mounted; your home directory and the container socket are not;
- `secrets/` directories, `.env` files and the host's `.venv` are hidden;
- no capabilities, `no-new-privileges`, read-only root filesystem, your own uid;
- memory (no swap), CPU and process limits, by default from `common/resource_caps.toml`.

It does **not** protect score integrity:

- bots are not isolated from each other, from the agent or from the referee. A bot can read the
  opponent's code, the seed key and hidden game state, or change the harness while it runs;
- `run.json` records `"backend": "container"`, `"scope": "whole-run"` and `"bot_isolation": false`,
  so such runs stay identifiable.

And it has these limits:

- The repository is writable. After a run, treat it as untrusted: check `git status` / re-clone
  before executing anything from it outside the container. `container/` and `.git` are mounted
  read-only, which is a speed bump, not a guarantee.
- Anything else in the repository is visible, including login copies kept in `runs/` for
  resumable runs.
- The network is open (agents need their API), so whatever the agent can read it can send out,
  including the forwarded API keys. Use keys you can revoke. For scoring with no agent, set
  `BENCH_CONTAINER_NETWORK=none`.

## Credentials

There are no host logins or keychains in the container. These variables are forwarded when set,
by name, so values never appear in the runtime's arguments:

`ANTHROPIC_API_KEY` `ANTHROPIC_AUTH_TOKEN` `ANTHROPIC_BASE_URL` `CLAUDE_CODE_OAUTH_TOKEN`
`OPENAI_API_KEY` `OPENAI_BASE_URL` `CODEX_API_KEY` `GEMINI_API_KEY` `GOOGLE_API_KEY`
`OPENROUTER_API_KEY` `MISTRAL_API_KEY` `XAI_API_KEY` `DEEPSEEK_API_KEY` `GROQ_API_KEY`
`HTTP_PROXY` `HTTPS_PROXY` `NO_PROXY` (and lower case) `BENCH_SEED_KEY_FILE`

Add others with `BENCH_CONTAINER_ENV="NAME1 NAME2"`.

## Settings

| Variable | Default |
| --- | --- |
| `BENCH_CONTAINER_RUNTIME` | `docker`, else `podman` |
| `BENCH_CONTAINER_IMAGE` | `bgrsibench-agent:latest` |
| `BENCH_CONTAINER_MEMORY` | `mem_cap_gb` (`16g`); covers the whole run, temporary files included |
| `BENCH_CONTAINER_CPUS` | `max_cores` (`6`), at most what the runtime has |
| `BENCH_CONTAINER_PIDS` | `4096` |
| `BENCH_CONTAINER_NETWORK` | `bridge` |
| `BENCH_CONTAINER_GPUS` | unset; `1` adds `--gpus all` (NVIDIA container runtime) |

## Differences from macOS

- **CPU and memory** are metered from `/proc` (CPU in 10 ms ticks, memory as proportional set
  size), so figures are not directly comparable with macOS runs.
- **GPU time is not metered**: `run.json` records `gpu_s` as unmeasured and a GPU-seconds cap is
  refused. There is no Metal/MPS or MLX. `--no-gpu` cannot hide a GPU passed with
  `BENCH_CONTAINER_GPUS=1`.
- **Seed key**: the home directory is temporary, so every call creates a new key and schedules do
  not repeat. To keep one, point `BENCH_SEED_KEY_FILE` at a mode 600 file of 32 random bytes in
  the repository (not under `secrets/`); agents in later runs can read it.
- **Agents**: tools that log in through the macOS keychain (`agy`, `vibe`) have no login here.
- **Time limits** are tuned on Apple Silicon; a slower CPU makes bots relatively weaker.

Tested with Docker on an arm64 Linux VM. Podman, rootless Docker, x86-64 and GPUs are untested.
