#!/usr/bin/env python3
"""run_dev.py: Run coding agents in isolated benchmark workspaces."""

import argparse
import json
import math
import os
import re
import resource
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parent.parent
if str(CODE_ROOT) not in sys.path:
    sys.path.insert(0, str(CODE_ROOT))

import jinja2

from common import isolation
from common.resources import (
    GpuLog,
    ProcLedger,
    ResourceCaps,
    Sampler,
    apply_resource_env,
    kill_pids,
    proc_exited,
    proc_rusage,
    resolve_caps,
)
from common.sandbox import rust_toolchain_paths
from devrun.budget import (
    LiveTokens,
    cost_usd,
    find_price,
    list_cost_from_tokens,
    metered_cpu_seconds,
    parse_tokens,
)
from harness import PROJECT_ROOT
from harness.config import (
    DEVELOPMENT_GAMES,
    GAME_INFO,
    OPEN_METHOD_CONDITION,
    get_condition_config,
    get_game_limits,
    load_config,
)
from harness.games import engine_of, get_adapter
from harness.isolation_record import OPERATOR_VARS

DEV_PROMPT = (
    "Read TASK.md and build the strongest legal bot you can within the available resources. "
    "Leave your final implementation where TASK.md says and document your work in NOTES.md."
)
RESUME_PROMPT = (
    "Your previous session in this workspace was interrupted before the deadline (for example by a temporary "
    "quota or rate limit). Continue from where you left off: run ./time_left.sh, inspect existing files in "
    "this workspace (your bot, .practice/, weights, TASK.md), and keep improving the bot and NOTES.md."
)


def arena_supports(game: str) -> bool:
    """Games listed in submissions/games.toml. TAG games and Can't Stop are not."""
    table = tomllib.loads((CODE_ROOT.parent / "submissions" / "games.toml").read_text())
    return game in table


def extract_session_id(tool: str, log_text: str) -> str | None:
    """Extract a resumable CLI conversation/session id from dev.log, if the tool emits one."""
    if not log_text:
        return None
    session_id: str | None = None
    for line in log_text.splitlines():
        s = line.strip()
        if not s.startswith("{"):
            continue
        try:
            obj = json.loads(s)
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue
        if tool == "agy" and obj.get("event") == "init" and obj.get("conversation_id"):
            session_id = str(obj["conversation_id"])
        elif tool == "claude" and obj.get("session_id"):
            session_id = str(obj["session_id"])
        elif (
            tool == "codex"
            and obj.get("type") == "thread.started"
            and obj.get("thread_id")
        ):
            session_id = str(obj["thread_id"])
    return session_id


def _resumable_tool_homes(parent: Path) -> set[str]:
    """Tool home directory names still referenced by a resumable or mid-crash sibling workspace."""
    keep: set[str] = set()
    crashed_attempts: set[str] = set()
    try:
        for child in parent.iterdir():
            if not child.is_dir():
                continue
            rj = child / "run.json"
            if rj.is_file():
                try:
                    data = json.loads(rj.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                res = data.get("resume") or {}
                if res.get("resumable") and res.get("tool_home"):
                    keep.add(str(res["tool_home"]))
            elif (child / "dev.log").is_file():
                # Interrupted before run.json was written; keep any matching tool home for --resume.
                crashed_attempts.add(child.name)
        if crashed_attempts:
            for child in parent.iterdir():
                if not child.is_dir():
                    continue
                for att in crashed_attempts:
                    if any(
                        child.name.startswith(f"_{t}_home_{att}_")
                        for t in ("agy", "codex", "opencode", "pi", "vibe")
                    ):
                        keep.add(child.name)
    except OSError:
        pass
    return keep


# muse exec reports tokens only when a run ends, so the per-run model-call cap is the bound on spend.
MUSE_MAX_MODEL_STEPS = 200


def slugify_agent(tool: str, model: str) -> str:
    clean_tool = re.sub(r"[^a-zA-Z0-9._-]+", "_", tool).strip("_").lower()
    clean_model = re.sub(r"[^a-zA-Z0-9._-]+", "_", model).strip("_").lower()
    return f"{clean_tool}_{clean_model}"


def parse_token_cap(value) -> float | None:
    """'none' (or None/'' in config) = uncapped; otherwise US dollars at API list price."""
    if value is None or str(value).strip().lower() in ("none", "", "off"):
        return None
    try:
        v = float(value)
    except (ValueError, TypeError):
        raise ValueError(
            f"--token-cap-usd must be a positive finite number or 'none', got {value!r}"
        )
    if not math.isfinite(v) or v <= 0:
        raise ValueError(
            f"--token-cap-usd must be a positive finite number or 'none', got {value!r}"
        )
    return v


def resolve_token_cap(
    cli_value, budget_cfg: dict, model: str, prices: dict
) -> tuple[float | None, float | None, str]:
    """Resolve this run's token stop in US dollars.

    A build is allowed a fixed amount of *work* (input-token equivalents), not a fixed number of dollars, so a tool
    whose context costs more per turn is not starved on the first two turns. A flat dollar cap still wins outright
    through --token-cap-usd. Returns (cap_usd, input_equiv or None, basis).
    """
    if cli_value is not None:
        return parse_token_cap(cli_value), None, "cli_usd"
    equiv_raw = budget_cfg.get("token_cap_input_equiv")
    if equiv_raw is not None and str(equiv_raw).strip().lower() not in (
        "",
        "none",
        "off",
    ):
        try:
            equiv = float(equiv_raw)
        except (TypeError, ValueError):
            equiv = float("nan")
        if not math.isfinite(equiv) or equiv <= 0:
            raise ValueError(
                f"config [budget].token_cap_input_equiv must be a positive number or 'none', "
                f"got {equiv_raw!r}"
            )
        key, price = find_price(model, prices)
        if not price or not price.get("input"):
            raise ValueError(
                f"no [prices] row with an input rate for model {model!r} (matched {key!r}); "
                "cannot price [budget].token_cap_input_equiv"
            )
        return equiv / 1_000_000 * float(price["input"]), equiv, "input_equiv"
    return parse_token_cap(budget_cfg.get("token_cap_usd")), None, "config_usd"


def resolve_run_token_cap(
    cli_value, budget_cfg: dict, model: str, prices: dict
) -> tuple[float | None, float | None, str]:
    """New runs default to resource-only accounting; only an explicit CLI value selects a historical token mode."""
    if cli_value is None:
        return None, None, "resources"
    return resolve_token_cap(cli_value, budget_cfg, model, prices)


# run.json records which harness version built it. The runner's own repo is a git worktree, so both fields come from
# the repo the runner lives in, and only harness code counts as a change: run directories, scratch output and the
# sub-repos (PyTAG, TabletopGames, ...) have their own history. These are the directories that define a run: the
# runner, the referee and league code, the shared sandbox/resource helpers, the bot API and the game rules.
HARNESS_DIRS = (
    "devrun",
    "harness",
    "common",
    "gameapi",
    "tag_games",
    "rust_games",
    "openspiel_ports",
    "config.toml",
)


def git_output(repo_root: Path, *args: str) -> str | None:
    """git's stdout for one read-only command, or None when git is missing or fails (a null field, not a crash)."""
    try:
        r = subprocess.run(
            ["git", "-C", str(repo_root), *args],
            capture_output=True,
            text=True,
            timeout=20,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def harness_provenance(repo_root: Path) -> dict:
    """`harness_commit` (`git rev-parse HEAD` of the repo the runner runs from) and `harness_dirty` (true when
    `git status --porcelain` lists a modified tracked file under HARNESS_DIRS) for this run's run.json."""
    commit = (git_output(repo_root, "rev-parse", "HEAD") or "").strip() or None
    status = git_output(
        repo_root, "status", "--porcelain", "--untracked-files=no", "--", *HARNESS_DIRS
    )
    return {
        "harness_commit": commit,
        "harness_dirty": None if status is None else bool(status.strip()),
    }


def setup_codex_home(path: Path) -> None:
    """Private CODEX_HOME per run (rollouts with live token_count events land in it, and no run sees another's
    sessions). Only the login is copied; --ignore-user-config keeps the owner's config out."""
    src = Path.home() / ".codex"
    for name in ("auth.json", "installation_id"):
        if (src / name).is_file():
            shutil.copy2(src / name, path / name)
            os.chmod(path / name, 0o600)


def return_codex_login(path: Path) -> None:
    """If codex refreshed its login inside the run, copy the new tokens back (the old refresh token may now be
    invalid), then remove the run's copy of the login."""
    run_auth, home_auth = path / "auth.json", Path.home() / ".codex" / "auth.json"
    try:
        if run_auth.is_file() and home_auth.is_file():
            new = json.loads(run_auth.read_text()).get("last_refresh") or ""
            old = json.loads(home_auth.read_text()).get("last_refresh") or ""
            if new > old:
                tmp = home_auth.with_suffix(".json.bench_tmp")
                shutil.copy2(run_auth, tmp)
                os.replace(tmp, home_auth)
    except Exception as e:
        sys.stderr.write(f"warning: could not compare codex logins: {e}\n")
    finally:
        try:
            run_auth.unlink()
        except OSError:
            pass
        shutil.rmtree(path, ignore_errors=True)


def setup_opencode_home(path: Path) -> None:
    """Private opencode data/state per run (XDG_DATA_HOME / XDG_STATE_HOME): a fresh session database, so no run sees
    another's transcripts, and the runner reads the run's own usage (subagent sessions included) from it. Only a
    non-empty login file is copied in (the zen free models need none)."""
    (path / "data" / "opencode").mkdir(parents=True, exist_ok=True)
    (path / "state").mkdir(parents=True, exist_ok=True)
    src = Path.home() / ".local" / "share" / "opencode" / "auth.json"
    try:
        if src.is_file() and src.stat().st_size > 2:
            shutil.copy2(src, path / "data" / "opencode" / "auth.json")
            os.chmod(path / "data" / "opencode" / "auth.json", 0o600)
    except OSError as e:
        sys.stderr.write(f"warning: could not copy opencode login: {e}\n")


def setup_pi_home(
    path: Path,
    model: str = "",
    litert_base_url: str | None = None,
    mlx_base_url: str | None = None,
) -> None:
    """Private PI_CODING_AGENT_DIR per run: only auth.json (OpenRouter login) and the model catalog are copied; the
    owner's sessions and settings stay out (and are denied in the sandbox). Local LiteRT models (`litert/<id>`,
    19 Dec 2026) and local MLX models (`mlx/<id>`, 21 Dec 2026) get no OpenRouter login: a run-private
    models.json names the runner-owned local sidecar instead."""
    src = Path.home() / ".pi" / "agent"
    litert_id = pi_local_model(model)
    mlx_id = pi_mlx_model(model)
    if litert_id or mlx_id:
        (path / "auth.json").write_text("{}\n")
        (path / "models-store.json").write_text("{}\n")
    else:
        for name in ("auth.json", "models-store.json"):
            if (src / name).is_file():
                shutil.copy2(src / name, path / name)
                os.chmod(path / name, 0o600)
    if (src / "bin" / "fd").is_file():
        (path / "bin").mkdir(exist_ok=True)
        shutil.copy2(src / "bin" / "fd", path / "bin" / "fd")
    if litert_id:
        # The runner-owned sidecar is an OpenAI-compatible chat completions server. Zero cost in models.json keeps
        # pi's reported provider charge at 0; local runs are judged by measured time and resources, not token price.
        (path / "models.json").write_text(
            json.dumps(
                {
                    "$schema": "https://pi.dev/schemas/models.schema.json",
                    "providers": {
                        "litert": {
                            "name": "LiteRT-LM local (Gemma 4 E2B, Apple Core AI)",
                            "baseUrl": litert_base_url or LITERT_BASE_URL,
                            "api": "openai-completions",
                            "apiKey": "local-litert",
                            "models": [
                                {
                                    "id": mid,
                                    "name": meta["name"],
                                    "contextWindow": meta["contextWindow"],
                                    "maxTokens": meta["maxTokens"],
                                    "cost": {
                                        "input": 0,
                                        "output": 0,
                                        "cacheRead": 0,
                                        "cacheWrite": 0,
                                    },
                                }
                                for mid, meta in LITERT_MODELS.items()
                            ],
                        }
                    },
                },
                indent=2,
            )
            + "\n"
        )
        settings = {
            "defaultProvider": "litert",
            "defaultModel": litert_id,
            "retry": {
                "enabled": True,
                "maxRetries": 2,
                "baseDelayMs": 1000,
                "maxAgentDelayMs": 4000,
            },
        }
        (path / "settings.json").write_text(json.dumps(settings) + "\n")
        return
    if mlx_id:
        # The runner-owned mlx_lm.server is an OpenAI-compatible chat completions server. Its CLI --model (and
        # --adapter-path) apply only when the request names the literal "default_model" alias
        # (ModelProvider._model_map/_adapter_map in mlx_lm/server.py); any other id is passed straight to
        # mlx_lm.load(), which would silently drop a LoRA adapter. So pi's model id is that alias; the real
        # weights path is the server's --model argument (see mlx_command) and is recorded in run.json.
        meta = load_mlx_models()[mlx_id]
        (path / "models.json").write_text(
            json.dumps(
                {
                    "$schema": "https://pi.dev/schemas/models.schema.json",
                    "providers": {
                        "mlx": {
                            "name": "MLX local (mlx_lm.server)",
                            "baseUrl": mlx_base_url or MLX_BASE_URL,
                            "api": "openai-completions",
                            "apiKey": "local-mlx",
                            "models": [
                                {
                                    "id": MLX_SERVED_ID,
                                    "name": meta["name"],
                                    "contextWindow": meta["contextWindow"],
                                    "maxTokens": meta["maxTokens"],
                                    "cost": {
                                        "input": 0,
                                        "output": 0,
                                        "cacheRead": 0,
                                        "cacheWrite": 0,
                                    },
                                }
                            ],
                        }
                    },
                },
                indent=2,
            )
            + "\n"
        )
        settings = {
            "defaultProvider": "mlx",
            "defaultModel": MLX_SERVED_ID,
            "retry": {
                "enabled": True,
                "maxRetries": 2,
                "baseDelayMs": 1000,
                "maxAgentDelayMs": 4000,
            },
        }
        (path / "settings.json").write_text(json.dumps(settings) + "\n")
        return
    # Free OpenRouter models hit upstream per-minute limits (shared pool, 429 rpm_limit_exceeded; smoke test 20 Nov):
    # pi's default 3 retries over ~14 s give up; back off up to 10 times (5 s doubling, max 60 s) instead. The waits
    # use the run's wall clock like any other slowness of the model.
    settings = {
        "retry": {
            "enabled": True,
            "maxRetries": 10,
            "baseDelayMs": 5000,
            "maxAgentDelayMs": 60000,
        }
    }
    name = model.partition("#")[0]
    if name.startswith("openrouter/"):
        # The owner's default model is a paid one: the run's default is the run's own free model.
        settings.update(
            {
                "defaultProvider": "openrouter",
                "defaultModel": name[len("openrouter/") :],
            }
        )
    (path / "settings.json").write_text(json.dumps(settings) + "\n")


def setup_agy_home(path: Path, workspace: Path) -> None:
    """Private HOME per agy run (20 Nov 2026). agy has no data-dir override (ANTIGRAVITY_GEMINI_DIR and
    ANTIGRAVITY_APP_DATA_DIR are ignored by the CLI) and keeps every past conversation, brain and summary database
    under ~/.gemini/antigravity-cli, so a run under the real HOME could read earlier attempts. The private HOME holds
    a fresh .gemini/antigravity-cli with only onboarding state and the owner's agent settings (trusted workspaces
    narrowed to this run), and .gemini/config/config.json with userSettings only (no plugins, sidecars, MCP servers).
    The login is the macOS Keychain item (service "gemini", read by /usr/bin/security, which finds the keychain via
    $HOME/Library/Keychains): Library/Keychains is a symlink to the real one, so a refreshed token is written straight
    to the real keychain and nothing needs copying back."""
    src = Path.home() / ".gemini"
    cli = path / ".gemini" / "antigravity-cli"
    (cli / "cache").mkdir(parents=True, exist_ok=True)
    (path / ".gemini" / "config").mkdir(parents=True, exist_ok=True)
    (path / "Library").mkdir(exist_ok=True)
    os.symlink(Path.home() / "Library" / "Keychains", path / "Library" / "Keychains")
    for rel in ("installation_id", "jetski_state.pbtxt", "cache/onboarding.json"):
        try:
            if (src / "antigravity-cli" / rel).is_file():
                shutil.copy2(src / "antigravity-cli" / rel, cli / rel)
        except OSError as e:
            sys.stderr.write(f"warning: could not copy agy {rel}: {e}\n")
    try:
        settings = json.loads((src / "antigravity-cli" / "settings.json").read_text())
    except (OSError, ValueError):
        settings = {}
    settings["trustedWorkspaces"] = [str(workspace.resolve())]
    (cli / "settings.json").write_text(json.dumps(settings, indent=2) + "\n")
    try:
        user_settings = (
            json.loads((src / "config" / "config.json").read_text()).get("userSettings")
            or {}
        )
    except (OSError, ValueError, AttributeError):
        user_settings = {}
    user_settings.pop("remoteControlHostname", None)
    (path / ".gemini" / "config" / "config.json").write_text(
        json.dumps({"userSettings": user_settings}, indent=2) + "\n"
    )


# Mistral Vibe (30 Nov 2026). Vibe ships only an ACP server; the wrapper in devrun/acp_client.py speaks ACP
# and is copied into each run's private home so it is readable inside the sandbox. VIBE_HOME is honoured by the
# binary (verified with a marker directory), so the owner's AGENTS.md, vibehistory and logs stay outside the run.
def resolve_vibe_acp() -> str:
    """The vibe-acp binary: $BENCH_VIBE_ACP, else `vibe-acp` on PATH, else let the shell report the missing executable."""
    configured = os.environ.get("BENCH_VIBE_ACP")
    if configured:
        return configured
    return shutil.which("vibe-acp") or "vibe-acp"


VIBE_ACP = resolve_vibe_acp()
VIBE_MODELS = (
    ("mistral-large-4-0", "high"),
    ("mistral-medium-latest", "high"),
    ("mistral-5-0-flash", "max"),
    ("mistral-5-0-nano", "max"),
    ("zai-glm-5-3", "max"),
    ("zai-glm-5-3-flash", "max"),
    ("deepseek-v4-1-flash-1017", "max"),
)


def setup_vibe_home(path: Path, model: str) -> None:
    """Private VIBE_HOME / HOME per vibe run: a minimal config (model aliases only), no AGENTS.md, history or logs.
    Vibe's Mistral login is the macOS Keychain item `ai.mistral.vibe` (no key file in ~/.vibe), reached by symlinking
    Library/Keychains into the private HOME, as agy does. A plaintext ~/.vibe/.env fallback is copied if one exists.
    Nothing here reads or prints a secret."""
    name = model.partition("#")[0]
    aliases = [(name, model.partition("#")[2] or "high")]
    aliases += [m for m in VIBE_MODELS if m[0] != name]
    lines = [f'active_model = "{name}"', "models = ["]
    lines += [
        f'    {{ thinking = "{effort}", alias = "{alias}" }},'
        for alias, effort in aliases
    ]
    lines += ["]", ""]
    (path / "config.toml").write_text("\n".join(lines))
    os.chmod(path / "config.toml", 0o600)
    src = Path.home() / ".vibe"
    env_file = src / ".env"
    if env_file.is_file():
        shutil.copy2(env_file, path / ".env")
        os.chmod(path / ".env", 0o600)
    (path / "Library").mkdir(exist_ok=True)
    keychains = Path.home() / "Library" / "Keychains"
    if keychains.exists() and not (path / "Library" / "Keychains").exists():
        os.symlink(keychains, path / "Library" / "Keychains")
    shutil.copy2(
        Path(__file__).resolve().parent / "acp_client.py", path / "acp_client.py"
    )


def return_login(run_auth: Path, home_auth: Path) -> None:
    """If the agent CLI refreshed its login inside the run (the file changed and is newer), copy it back atomically.
    The run's copy is then removed with the private home."""
    try:
        if run_auth.is_file() and home_auth.is_file():
            if (
                run_auth.read_bytes() != home_auth.read_bytes()
                and run_auth.stat().st_mtime > home_auth.stat().st_mtime
            ):
                # Never copy back a half-written file, and never copy back an
                # empty one: an isolated home that starts without a login
                # writes "{}", which is newer than the owner's file and once
                # replaced a working OpenRouter login (17 Dec 2026).
                if not json.loads(run_auth.read_text()):
                    return
                tmp = home_auth.with_suffix(".json.bench_tmp")
                shutil.copy2(run_auth, tmp)
                os.chmod(tmp, 0o600)
                os.replace(tmp, home_auth)
    except Exception as e:
        sys.stderr.write(
            f"warning: could not return refreshed login {home_auth}: {e}\n"
        )


# An agent gets an allowlisted environment, not the launcher's. The full environment had passed on SSH_AUTH_SOCK
# (the owner's SSH agent, connectable from inside the sandbox) and, for runs launched from a T3 child, T3's MCP
# endpoint and bearer token (scratch/v7_reviews/sandbox/REPORT.md, finding 9). The runner adds its own
# variables (PWD, TMPDIR, tool homes, thread caps) after this.
AGENT_ENV_KEEP = frozenset(
    {
        "PATH",
        "HOME",
        "USER",
        "LOGNAME",
        "SHELL",
        "TERM",
        "LANG",
        "TZ",
        "__CF_USER_TEXT_ENCODING",
        "JAVA_HOME",
        "PYTHONPATH",
        "VIRTUAL_ENV",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "NO_PROXY",
        "http_proxy",
        "https_proxy",
        "no_proxy",
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
        "REQUESTS_CA_BUNDLE",
        "NODE_EXTRA_CA_CERTS",
    }
)
AGENT_ENV_KEEP_PREFIXES = ("LC_", "BENCH_")


def agent_base_env(environ=None) -> dict:
    """The launcher's variables an evaluated agent may inherit."""
    environ = os.environ if environ is None else environ
    keep = AGENT_ENV_KEEP
    if isolation.in_container():
        # The container has no host logins: agents authenticate with the API keys that container/run.sh
        # forwarded, and the image's Rust toolchain is found through these two variables.
        keep = keep | {"CARGO_HOME", "RUSTUP_HOME", "IS_SANDBOX"}
        keep |= set(environ.get("BENCH_CONTAINER_FORWARDED", "").split())
    return {
        k: v
        for k, v in environ.items()
        if (k in keep or k.startswith(AGENT_ENV_KEEP_PREFIXES))
        and k not in OPERATOR_VARS
    }


def isolation_log_path(workspace: Path) -> Path:
    """Each session's isolation, written when it starts: a session that is interrupted leaves no run.json.
    Beside the workspace, where a sandboxed agent cannot write."""
    return workspace.parent / f"_isolation_{workspace.name}.json"


def session_isolation(backend: isolation.IsolationBackend) -> dict:
    """run.json's record for one session. Unsandboxed bots (in the eval server's matches) make it unsafe too."""
    record = backend.describe()
    if isolation.bots_unsafe_requested():
        record = {
            **record,
            "unsafe": True,
            "bot_processes": "unsandboxed (BENCH_BOT_NO_SANDBOX=1)",
        }
    return record


def prior_session_isolation(prior_run: dict, log_path: Path) -> list[dict]:
    """The distinct isolation records of a workspace's earlier sessions. A run.json from before the field was
    recorded is a sandboxed one, unless it says "sandboxed": false."""
    records = []
    if prior_run:
        legacy = prior_run.get("isolation") or {
            "unsafe": prior_run.get("sandboxed") is False
        }
        records = [legacy] + [
            s.get("isolation") or legacy for s in prior_run.get("sessions") or []
        ]
    try:
        records += json.loads(log_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    unique: list[dict] = []
    for record in records or [{"unsafe": False}]:
        if record not in unique:
            unique.append(record)
    return unique


def isolation_differs(prior: dict, current: dict) -> bool:
    return bool(prior.get("unsafe")) != bool(current.get("unsafe")) or prior.get(
        "backend", current.get("backend")
    ) != current.get("backend")


# An agent can reach ~/Library/Keychains (agy and Vibe read their logins there, see setup_agy_home
# and setup_vibe_home), so without a rule any evaluated agent could run `/usr/bin/security dump-keychain`, which
# lists every item's service and account without a prompt, or ask for a secret, which puts a keychain prompt on the
# owner's screen. The keychain CLI stays executable only for the tools that read their own login through it, which
# is each tool's own binary's business and was measured, never assumed:
#   agy    - the Keychain item "gemini" (the binary carries the /usr/bin/security path);
#   vibe   - its ACP client dies at session/new with `[Errno 1] Operation not permitted: '/usr/bin/security'` when
#            the CLI is denied (smoke build, 1 Dec 2026), so it reads the "ai.mistral.vibe" item through it;
#   claude - its OAuth login is the Keychain item "Claude Code-credentials", read with
#            `security find-generic-password ... -w`; ~/.claude is denied, so no file holds it. With the CLI denied
#            `claude auth status` reports loggedIn false / authMethod none, and true / claude.ai without the deny.
# The rest read the login file the runner copies into their private home: with the CLI denied `codex login status`
# still reports the ChatGPT login, `pi auth check --provider openrouter` reports ready, and opencode's own auth is
# its auth.json (its only `security find-generic-password` call imports Claude Code's login, a feature no run uses).
# Denying the CLI to a tool of the first group breaks its login, so every change here needs a smoke build.
KEYCHAIN_CLI = "/usr/bin/security"
KEYCHAIN_CLI_TOOLS = ("agy", "vibe", "claude")


def agent_deny_exec_paths(tool: str) -> list[str]:
    """Programs this tool's agent profile may not execute: the keychain CLI, except for the tools that read their
    login through it."""
    return [] if tool in KEYCHAIN_CLI_TOOLS else [KEYCHAIN_CLI]


def wrap_agent_command(
    backend: isolation.IsolationBackend,
    tool: str,
    cmd: list[str],
    repo_root: Path,
    workspace: Path,
    readable_paths: Sequence[Path | str],
    writable_paths: Sequence[Path | str],
    listable_dirs: Sequence[Path | str],
    write_protected_paths: Sequence[Path | str] | None = None,
    allow_gpu: bool = True,
) -> list[str]:
    """Isolation wrap for one agent process, carrying the keychain-CLI deny for the tools that do not need it and
    the run's GPU policy (--no-gpu adds the Metal deny to the seatbelt profile)."""
    return backend.wrap_agent_command(
        cmd,
        workspace=workspace,
        readable_paths=readable_paths,
        writable_paths=writable_paths,
        repo_root=repo_root,
        listable_dirs=listable_dirs,
        write_protected_paths=write_protected_paths,
        deny_exec_paths=agent_deny_exec_paths(tool),
        gpu=allow_gpu,
    )


# Private tool homes sit beside the workspace and normally go in the finally block. A runner killed with SIGKILL, an
# OOM kill or a restart leaves them behind with a copy of the owner's login (14 found on 30 Nov 2026). Each home now
# records its runner's PID, and every run scrubs the logins out of dead homes in its game directory at start.
TOOL_HOME_PREFIXES = (
    "_codex_home_",
    "_opencode_home_",
    "_pi_home_",
    "_agy_home_",
    "_vibe_home_",
)
TOOL_HOME_OWNER = ".bench_owner_pid"
TOOL_HOME_SECRET_NAMES = ("auth.json", ".env", ".credentials.json", "oauth_creds.json")


def mark_tool_home(path: Path) -> None:
    (path / TOOL_HOME_OWNER).write_text(f"{os.getpid()}\n")


def _tool_home_owner_alive(home: Path) -> bool:
    try:
        pid = int((home / TOOL_HOME_OWNER).read_text().strip())
    except (OSError, ValueError):
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


def scrub_dead_tool_homes(parent: Path, min_age_s: float = 6 * 3600) -> list[str]:
    """Remove login copies (and shell snapshots, which hold exported variables) from tool homes whose runner is gone:
    the owner PID is dead, or, for homes made before owner files existed, the home is older than min_age_s. Logs and
    session databases stay, since they can hold a run's only usage record. A refreshed login is returned first, as the
    normal cleanup does."""
    scrubbed: list[str] = []
    try:
        homes = [
            p
            for p in parent.iterdir()
            if p.is_dir() and p.name.startswith(TOOL_HOME_PREFIXES)
        ]
    except OSError:
        return scrubbed
    now = time.time()
    keep_homes = _resumable_tool_homes(parent)
    for home in homes:
        try:
            if home.name in keep_homes:
                continue
            if (home / TOOL_HOME_OWNER).exists():
                if _tool_home_owner_alive(home):
                    continue
            elif now - home.stat().st_mtime < min_age_s:
                continue
            if home.name.startswith("_codex_home_"):
                run_auth, home_auth = (
                    home / "auth.json",
                    Path.home() / ".codex" / "auth.json",
                )
                if run_auth.is_file() and home_auth.is_file():
                    new = json.loads(run_auth.read_text()).get("last_refresh") or ""
                    old = json.loads(home_auth.read_text()).get("last_refresh") or ""
                    if new > old:
                        tmp = home_auth.with_suffix(".json.bench_tmp")
                        shutil.copy2(run_auth, tmp)
                        os.chmod(tmp, 0o600)
                        os.replace(tmp, home_auth)
            elif home.name.startswith("_pi_home_"):
                return_login(
                    home / "auth.json", Path.home() / ".pi" / "agent" / "auth.json"
                )
            elif home.name.startswith("_opencode_home_"):
                return_login(
                    home / "data" / "opencode" / "auth.json",
                    Path.home() / ".local" / "share" / "opencode" / "auth.json",
                )
            for p in list(home.rglob("*")):
                if p.is_symlink() and p.name == "Keychains":
                    p.unlink()
                elif p.is_file() and p.name in TOOL_HOME_SECRET_NAMES:
                    p.unlink()
            snap = home / "shell_snapshots"
            if snap.is_dir():
                shutil.rmtree(snap, ignore_errors=True)
            scrubbed.append(home.name)
        except Exception as e:
            sys.stderr.write(
                f"warning: could not scrub leftover tool home {home}: {e}\n"
            )
    return scrubbed


def _exit_on_signal(signum, _frame):
    """SIGTERM / SIGHUP end the runner through SystemExit, so the finally block still kills the agent's process
    group and removes the private home with its login copy (Python's default handler skips finally blocks)."""
    raise SystemExit(128 + signum)


QUOTA_MARKERS = (
    "rate limit",
    "rate_limit",
    "rate-limit",
    "ratelimit",
    "quota",
    "resource_exhausted",
    "429",
    "insufficient_quota",
    "usage limit",
    "usage_limit",
    "too many requests",
    "free-models-per-day",
    "credits",
)


def final_error_text(tool: str, log_text: str) -> str | None:
    """The error that ended an opencode / pi run, if its last JSON event is one (structured, so numbers in tool
    output cannot trigger it)."""
    last = None
    last_pi_assistant = None
    for line in log_text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            m = json.loads(line)
        except ValueError:
            continue
        last = m
        if (
            tool == "pi"
            and m.get("type") == "message_end"
            and (m.get("message") or {}).get("role") == "assistant"
        ):
            last_pi_assistant = m["message"]
    if (
        tool == "pi"
        and last_pi_assistant is not None
        and last_pi_assistant.get("stopReason") == "error"
    ):
        return str(last_pi_assistant.get("errorMessage") or "error")
    if tool == "opencode" and isinstance(last, dict) and last.get("type") == "error":
        return json.dumps(last)[:4000]
    if tool == "muse" and isinstance(last, dict):
        # The run always ends on a terminal record; only a non-completed one is an error.
        payload = last.get("payload") or {}
        if str(last.get("payload_type", "")).startswith("run.terminal"):
            if payload.get("terminal") == "completed":
                return None
            return json.dumps(payload)[:4000]
    return None


def vibe_error_text(workspace: Path) -> str:
    """The structured ACP error / non-end_turn stop reason that ended a vibe run (never a free-text log search)."""
    parts: list[str] = []
    for path in (workspace / "acp.jsonl", workspace / ".vibe_usage.json"):
        try:
            for line in path.read_text(errors="replace").splitlines():
                if not line.lstrip().startswith("{"):
                    continue
                m = json.loads(line)
                msg = m.get("message", m)
                if isinstance(msg, dict):
                    if "error" in msg:
                        parts.append(json.dumps(msg["error"])[:2000])
                    stop = msg.get("stopReason") or (msg.get("result") or {}).get(
                        "stopReason"
                    )
                    if stop and stop != "end_turn":
                        parts.append(f"stopReason={stop}")
                elif isinstance(msg, str) and msg:
                    parts.append(msg[:2000])
        except (OSError, ValueError, AttributeError):
            continue
    return " | ".join(parts[-5:])


# ---------------------------------------------------------------------------------------------------------------------
# pi / OpenRouter spending guards (owner, 20 Nov 2026: spend nothing on OpenRouter).
#  1. only `openrouter/<id>:free` models, checked before anything is created;
#  2. the run's settings name the same free model as default, and the run is killed if any assistant message names
#     another model (pi's own default is a paid model);
#  3. the run is killed if any response reports a nonzero provider charge (usage.cost.total);
#  4. the account's `usage` (GET /api/v1/key) is checked before and after every pi run against the baseline in
#     PI_BASELINE; any rise (or a failed check) stops all pi runs via the PI_STOP file.
# ---------------------------------------------------------------------------------------------------------------------
PI_STOP = PROJECT_ROOT / "devrun" / "PI_STOP"
PI_BASELINE = PROJECT_ROOT / "devrun" / "pi_openrouter_baseline.json"

# Local LiteRT-LM route (19 Dec 2026): each run starts its own `litert-lm serve` child on an ephemeral localhost port,
# with Gemma 4 E2B on Apple Core AI (Neural Engine). pi drives it through a run-private models.json (provider
# "litert", OpenAI chat completions). The child is a `model_server` root in ProcLedger and a ResourceCaps member, so
# its CPU and memory are charged to the build; runner ownership also makes its end-of-run rusage exact. OpenRouter's
# account guards do not apply to these runs. LITERT_BASE_URL is only the dry-run/default test endpoint.
LITERT_BASE_URL = "http://127.0.0.1:19379/v1"
LITERT_CONFIG = CODE_ROOT / "devrun" / "litert_config.json"
LITERT_MODELS = {
    "gemma-4-e2b-coreai-32k": {
        "name": "Gemma 4 E2B Core AI 32k (ANE)",
        "contextWindow": 32768,
        "maxTokens": 4096,
    },
    "gemma-4-e2b-coreai-4k": {
        "name": "Gemma 4 E2B Core AI 4k (ANE)",
        "contextWindow": 4096,
        "maxTokens": 2048,
    },
}


def pi_local_model(model: str) -> str | None:
    """The local LiteRT model id of `litert/<id>[#thinking]`, or None for any other pi model."""
    name = model.partition("#")[0]
    if name.startswith("litert/") and name[len("litert/") :] in LITERT_MODELS:
        return name[len("litert/") :]
    return None


def pi_model_ok(model: str) -> bool:
    name = model.partition("#")[0]
    return (
        bool(pi_local_model(name))
        or bool(pi_mlx_model(name))
        or (
            name.startswith("openrouter/")
            and name.endswith(":free")
            and len(name) > len("openrouter/:free")
        )
    )


def litert_command() -> tuple[str, Path] | None:
    """The LiteRT-LM executable and config, from the environment or PATH; never a machine-specific default."""
    executable = os.environ.get("BENCH_LITERT_LM") or shutil.which("litert-lm")
    config = Path(os.environ.get("BENCH_LITERT_CONFIG") or LITERT_CONFIG)
    if not executable or not config.is_file():
        return None
    return executable, config


def local_ephemeral_endpoint() -> tuple[str, int]:
    """Reserve an ephemeral localhost port for one runner-owned sidecar."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = int(sock.getsockname()[1])
    return f"http://127.0.0.1:{port}/v1", port


def litert_ephemeral_endpoint() -> tuple[str, int]:
    return local_ephemeral_endpoint()


def litert_server_models(
    base_url: str = LITERT_BASE_URL, timeout: float = 30.0
) -> list[str] | None:
    """Model ids listed by a LiteRT-LM sidecar (GET /v1/models), or None when it cannot be reached.

    The sidecar serves requests serially, so a GET can wait behind an in-flight generation/cancellation."""
    import urllib.request

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"{base_url}/models", timeout=timeout) as r:
            data = json.loads(r.read().decode())
        return sorted(
            str(m["id"])
            for m in data.get("data") or []
            if isinstance(m, dict) and m.get("id")
        )
    except Exception:
        return None


def wait_for_litert(
    proc: subprocess.Popen, base_url: str, timeout: float = 300.0, on_poll=None
) -> list[str] | None:
    """Wait for a new sidecar to load its config and answer /v1/models.

    on_poll runs before every readiness request so startup CPU, memory and GPU are sampled too.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if on_poll is not None:
            on_poll()
        listed = litert_server_models(base_url, timeout=2.0)
        if listed is not None:
            return listed
        if proc.poll() is not None:
            return None
        time.sleep(0.25)
    return None


# Local MLX route (21 Dec 2026): each run starts its own `mlx_lm.server` child on an ephemeral localhost port,
# with a local Gemma 4 (4-bit) on Apple silicon. pi drives it through a run-private models.json (provider "mlx",
# OpenAI chat completions). The child is a `model_server` root in ProcLedger and a ResourceCaps member, so its
# CPU and memory are charged to the build; runner ownership also makes its end-of-run rusage exact. OpenRouter's
# account guards do not apply to these runs. MLX_BASE_URL is only the dry-run/default test endpoint.
MLX_BASE_URL = "http://127.0.0.1:19380/v1"
MLX_CONFIG = CODE_ROOT / "devrun" / "mlx_config.json"
MLX_SERVER_ENV = "BENCH_MLX_SERVER"
MLX_ADAPTER_ENV = "BENCH_MLX_ADAPTER_PATH"
# The only request id for which mlx_lm.server applies its CLI --model/--adapter-path (see setup_pi_home).
MLX_SERVED_ID = "default_model"


def load_mlx_models(config_path: Path | None = None) -> dict[str, dict]:
    """The local MLX model catalog (`mlx/<id>` -> {hf_model, name, contextWindow, maxTokens, adapter_path})."""
    path = (
        Path(config_path)
        if config_path is not None
        else Path(os.environ.get("BENCH_MLX_CONFIG") or MLX_CONFIG)
    )
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"MLX config {path} must be a JSON object keyed by model id")
    return data


def pi_mlx_model(model: str) -> str | None:
    """The local MLX model id of `mlx/<id>[#thinking]`, or None for any other pi model."""
    name = model.partition("#")[0]
    if not name.startswith("mlx/"):
        return None
    model_id = name[len("mlx/") :]
    try:
        known = load_mlx_models()
    except (OSError, ValueError):
        return None
    return model_id if model_id in known else None


def pi_local_kind(model: str) -> str | None:
    """Which runner-owned local sidecar serves this pi model: "litert", "mlx", or None (OpenRouter)."""
    if pi_local_model(model):
        return "litert"
    if pi_mlx_model(model):
        return "mlx"
    return None


def _hf_hub_cache_dir(hub_cache: Path | None = None) -> Path:
    if hub_cache is not None:
        return Path(hub_cache)
    env_cache = os.environ.get("HUGGINGFACE_HUB_CACHE")
    if env_cache:
        return Path(env_cache)
    hf_home = os.environ.get("HF_HOME")
    if hf_home:
        return Path(hf_home) / "hub"
    return Path.home() / ".cache" / "huggingface" / "hub"


def resolve_mlx_model_path(hf_model: str, hub_cache: Path | None = None) -> str:
    """The local HF-cache snapshot path for `hf_model` when one is downloaded, else `hf_model` unchanged.

    Handing mlx_lm.server the snapshot directory keeps it offline (no hub round-trip, inside or outside the
    sandbox); a cold id is passed through and the server resolves/downloads it itself.
    """
    if not hf_model or "/" not in hf_model or Path(hf_model).is_absolute():
        return hf_model
    org, repo = hf_model.split("/", 1)
    snapshots = (
        _hf_hub_cache_dir(hub_cache)
        / f"models--{org}--{repo.replace('/', '--')}"
        / "snapshots"
    )
    if snapshots.is_dir():
        found = [p for p in snapshots.iterdir() if p.is_dir()]
        if found:
            return str(max(found, key=lambda p: (p.stat().st_mtime, p.name)))
    return hf_model


def mlx_server_binary() -> str:
    """The mlx_lm.server executable: $BENCH_MLX_SERVER, else on PATH, else the uv-tool install location."""
    configured = os.environ.get(MLX_SERVER_ENV)
    if configured:
        return configured
    return shutil.which("mlx_lm.server") or str(
        Path.home() / ".local" / "bin" / "mlx_lm.server"
    )


def _mlx_adapter_path(
    model_id: str,
    adapter_path: str | None = None,
    config_path: Path | None = None,
) -> str | None:
    """Stage 2 LoRA adapter for a run: explicit argument > $BENCH_MLX_ADAPTER_PATH > mlx_config.json."""
    if adapter_path:
        return adapter_path
    from_env = os.environ.get(MLX_ADAPTER_ENV)
    if from_env:
        return from_env
    meta = load_mlx_models(config_path).get(model_id) or {}
    return meta.get("adapter_path") or None


def mlx_command(
    model_id: str,
    port: int,
    *,
    adapter_path: str | None = None,
    config_path: Path | None = None,
) -> list[str]:
    """The mlx_lm.server argv serving `model_id` (a key of mlx_config.json) on 127.0.0.1:`port`."""
    models = load_mlx_models(config_path)
    if model_id not in models:
        raise ValueError(
            f"unknown MLX model id {model_id!r} (known: {sorted(models)}); "
            f"add it to {MLX_CONFIG} or set BENCH_MLX_CONFIG"
        )
    meta = models[model_id]
    cmd = [
        mlx_server_binary(),
        "--model",
        resolve_mlx_model_path(str(meta["hf_model"])),
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--max-tokens",
        str(meta.get("maxTokens", 4096)),
    ]
    adapter = _mlx_adapter_path(model_id, adapter_path, config_path)
    if adapter:
        cmd += ["--adapter-path", str(adapter)]
    return cmd


def mlx_server_models(
    base_url: str = MLX_BASE_URL, timeout: float = 30.0
) -> list[str] | None:
    """Model ids listed by an mlx_lm.server sidecar (GET /v1/models), or None when it cannot be reached."""
    import urllib.request

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"{base_url}/models", timeout=timeout) as r:
            data = json.loads(r.read().decode())
        return sorted(
            str(m["id"])
            for m in data.get("data") or []
            if isinstance(m, dict) and m.get("id")
        )
    except Exception:
        return None


def wait_for_mlx(
    proc: subprocess.Popen, base_url: str, timeout: float = 300.0, on_poll=None
) -> list[str] | None:
    """Wait for a new sidecar to answer /v1/models. on_poll runs before every readiness request so startup
    CPU, memory and GPU are sampled too. /v1/models answers once the HTTP server is up (the default model
    loads in the server's generation thread); the listed ids are the HF-cache repo ids plus the resolved
    --model path, never the "default_model" alias pi requests."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if on_poll is not None:
            on_poll()
        listed = mlx_server_models(base_url, timeout=2.0)
        if listed is not None:
            return listed
        if proc.poll() is not None:
            return None
        time.sleep(0.25)
    return None


def stop_owned_process(proc: subprocess.Popen | None, timeout: float = 5.0) -> None:
    """Terminate and reap a runner-owned child, escalating to SIGKILL when needed."""
    if proc is None:
        return
    try:
        if proc.poll() is None:
            proc.terminate()
        proc.wait(timeout=timeout)
    except Exception:
        try:
            proc.kill()
            proc.wait(timeout=1.0)
        except Exception:
            pass


def openrouter_account_usage() -> float | None:
    """The account's `usage` (USD) from GET /api/v1/key, with the token from ~/.pi/agent/auth.json (never printed or
    logged). None if it cannot be read."""
    import urllib.request

    try:
        auth = (
            json.loads((Path.home() / ".pi" / "agent" / "auth.json").read_text()).get(
                "openrouter"
            )
            or {}
        )
        token = auth.get("access") or auth.get("key")
        if not token:
            return None
        req = urllib.request.Request(
            "https://openrouter.ai/api/v1/key",
            headers={"Authorization": f"Bearer {token}"},
        )
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.loads(r.read().decode()).get("data") or {}
        u = data.get("usage")
        return float(u) if u is not None else None
    except Exception:
        return None


def pi_stop(reason: str) -> None:
    try:
        with open(PI_STOP, "a") as f:
            f.write(f"{datetime.now().isoformat()} {reason}\n")
    except OSError:
        pass


def pi_baseline() -> float | None:
    try:
        return float(json.loads(PI_BASELINE.read_text())["usage"])
    except Exception:
        return None


def provider_retry_count(tool: str, log_text: str) -> int | None:
    """pi: automatic retries after provider errors (rate limits), so a slowed-down run is visible in run.json."""
    if tool != "pi":
        return None
    return log_text.count('"type":"auto_retry_start"')


BUDGET_LEFT_SH = """#!/usr/bin/env bash
# Budget left for this run (resource accounting; historical token caps remain explicit). The runner updates
# .budget_status.json about once a second.
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec __PY__ "$DIR/.budget_left.py" "$DIR"
"""

BUDGET_LEFT_PY = """import json, pathlib, sys, time
p = pathlib.Path(sys.argv[1])
try:
    st = json.loads((p / ".budget_status.json").read_text())
except Exception:
    st = {}
try:
    start = float((p / ".start").read_text().strip())
    budget = float((p / ".budget").read_text().strip())
    rem = max(0.0, budget - (time.time() - start))
except Exception:
    rem, budget = float("nan"), float("nan")
print(f"{rem:.1f}s left")
print(f"wall clock: {rem:.0f} of {budget:.0f} s left")
cap, used = st.get("cpu_cap_s"), st.get("cpu_used_s")
if used is not None:
    if cap is not None:
        print(f"CPU: {used:.1f} of {cap:.0f} CPU-core-seconds used, {max(0.0, cap - used):.1f} left "
              "(everything you run counts, including test matches)")
    else:
        print(f"CPU: {used:.1f} CPU-core-seconds used (logged; no cumulative cap)")
tc, cost = st.get("token_cap_usd"), st.get("cost_usd")
tok = st.get("tokens") or {}
if tok:
    evidence = f"; ${cost:.3f} API-list-price evidence" if cost is not None else ""
    cap_text = f"; cap ${tc:.2f}" if tc else "; no token cap"
    print(f"tokens: {tok.get('input_tokens_total') or 0:,} input "
          f"({tok.get('cached_input_tokens') or 0:,} cached), {tok.get('output_tokens') or 0:,} output"
          f"{evidence}{cap_text}")
elif cost is None:
    what = "no usage reported yet" if st.get("token_usage_live") else "usage not available for this tool"
    print(f"tokens: {what}" + (f" (cap ${tc:.2f})" if tc else ""))
elif tc:
    stop = st.get("token_stop_usd")
    stop_s = (f"; the run stops at ${stop:.3f} (cap minus the largest single response so far)"
              if stop is not None and stop < tc else "")
    print(f"tokens: ${cost:.3f} of ${tc:.2f} used (API list price), ${max(0.0, (stop if stop is not None else tc) - cost):.3f} left{stop_s}")
else:
    print(f"tokens: ${cost:.3f} used (API list price), no cap")
if st.get("gpu_s") is not None:
    gpu_cap = st.get("gpu_cap_s")
    gpu_cap_text = f" of {gpu_cap:.0f} s capped" if gpu_cap is not None else " logged; Apple Neural Engine time not measured"
    print(f"GPU: {st['gpu_s']:.1f} s Metal GPU time used{gpu_cap_text}")
"""


def kill_process_group(pgid: int) -> None:
    try:
        os.killpg(pgid, signal.SIGTERM)
    except ProcessLookupError:
        return
    except Exception:
        pass

    t0 = time.time()
    while time.time() - t0 < 1.0:
        try:
            os.killpg(pgid, 0)
            time.sleep(0.05)
        except ProcessLookupError:
            return
        except Exception:
            break

    try:
        os.killpg(pgid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    except Exception:
        pass


class VibeLiveTokens:
    """Live token cost of a vibe ACP run, read from the JSON file acp_client.py updates atomically.

    Vibe reports cumulative session usage in `usage_update` notifications and in the session/prompt result. It does
    not report a per-response delta, so the `cap minus largest response` early-stop rule cannot apply: the run stops
    at the cap itself. run.json records that separately (`token_stop_rule`)."""

    def __init__(self, model: str, prices: dict, usage_path: Path):
        self.model, self.prices = model, prices
        self.price_key, self.price = find_price(model, prices)
        self.usage_path = Path(usage_path)
        self.max_request_cost = 0.0
        self.last: dict | None = None
        self.monitor_started_at = time.time()
        self.monitor_stopped_at: float | None = None
        self.poll_count = 0
        self.last_poll_time: float | None = None

    def stop(self) -> None:
        if self.monitor_stopped_at is None:
            self.monitor_stopped_at = time.time()

    def poll(self) -> None:
        self.poll_count += 1
        self.last_poll_time = time.time()
        try:
            self.last = json.loads(self.usage_path.read_text())
        except (OSError, ValueError):
            pass

    def summary(self) -> dict | None:
        u = self.last or {}
        inp = int(u.get("promptTokens") or 0)
        if not inp and not (u.get("events") or 0):
            return None
        cached = int(u.get("cachedTokens") or u.get("cachedReadTokens") or 0)
        uncached = max(0, inp - cached)
        out = int(u.get("completionTokens") or 0)
        reasoning = int(u.get("thoughtTokens") or 0)
        cw = int(u.get("cachedWriteTokens") or 0)
        cost = cost_usd(self.price, uncached, cached, out, cw)
        return {
            "mode": "live" if u.get("is_live") else "final_only",
            "is_live": bool(u.get("is_live")),
            "source": "vibe ACP usage_update + session/prompt usage",
            "events_count": int(u.get("events") or 0),
            "input_tokens_total": inp,
            "input_tokens_uncached": uncached,
            "cached_input_tokens": cached,
            "cache_creation_input_tokens": cw or None,
            "output_tokens": out,
            "reasoning_tokens": reasoning or None,
            "output_includes_reasoning": None,
            "cost_usd": None,
            "cost_usd_list": round(cost, 6) if self.price else None,
            "price_key": self.price_key,
            "price_evidence": {
                "price_key": self.price_key,
                "model": self.model,
                "rates": {
                    k: v
                    for k, v in (self.price or {}).items()
                    if k not in ("match", "note", "source", "checked", "status")
                }
                if self.price
                else None,
                "rule": (self.price or {}).get("rule"),
                "note": "Vibe reports cumulative tokens only; completionTokens is output, thoughtTokens is recorded "
                "separately and not added (it may already be included). No per-response delta: no early stop.",
            },
            "vibe_stop_reason": u.get("stopReason"),
            "vibe_config": u.get("config"),
            "vibe_advertised_options": u.get("advertised_options"),
            "vibe_error": u.get("error"),
            "monitor_state": {
                "started_at": self.monitor_started_at,
                "stopped_at": self.monitor_stopped_at,
                "poll_count": self.poll_count,
                "last_poll_time": self.last_poll_time,
                "active": self.monitor_stopped_at is None,
            },
        }


def build_launch_cmd(
    tool: str,
    model: str,
    wall_minutes: float,
    workspace: Path | None = None,
    tool_home: Path | None = None,
    *,
    is_resume: bool = False,
    resume_session_id: str | None = None,
) -> list[str]:
    budget_m = max(1, int(wall_minutes) + 1)
    prompt = RESUME_PROMPT if is_resume else DEV_PROMPT
    if tool == "agy":
        base_model, sep, effort = model.partition("#")
        cmd = [
            "agy",
            "--model",
            base_model,
        ]
        if sep and effort:
            cmd += ["--effort", effort]
        if is_resume and resume_session_id:
            cmd += ["--resume", resume_session_id]
        cmd += [
            "--print-timeout",
            f"{budget_m}m",
            "--dangerously-skip-permissions",
            # stream-json carries per-step usage records.
            "--output-format",
            "stream-json",
            "-p",
            prompt,
        ]
        return cmd
    elif tool == "opencode":
        # 20 Nov 2026: --format json carries per-step token usage (live token cap). The model may carry a variant
        # ("provider/model#high"), which opencode parses itself. PWD must be the workspace (set by the runner).
        return [
            "opencode",
            "run",
            "--standalone",
            "--format",
            "json",
            "-m",
            model,
            prompt,
        ]
    elif tool == "muse":
        # 17 Dec 2026. model: "muse-ember-1.1#max". --yolo because the run is already inside the runner's sandbox and
        # approval prompts would stall a headless build; --no-session-log keeps event logs out of ~/.muse;
        # --no-foreign-personal-context stops the CLI reading ~/.claude, which the run sandbox denies (17 Dec 2026);
        # the model step cap bounds spend, since the CLI reports tokens only after the run.
        name, _, effort = model.partition("#")
        return [
            "muse",
            "exec",
            "--json",
            "--yolo",
            # muse applies its own sandbox to shell commands and cannot nest inside the runner's (17 Dec 2026: a
            # practice match got EPERM on a workspace directory that the runner's profile allows). The switches are
            # explicit because --yolo alone did not lift it.
            "--disable-sandbox",
            "--disable-approval",
            "--no-session-log",
            "--no-foreign-personal-context",
            "--model",
            name,
            "--reasoning-effort",
            effort or "max",
            "--max-model-steps",
            str(MUSE_MAX_MODEL_STEPS),
            prompt,
        ]
    elif tool == "pi":
        # 20 Nov 2026. model: "openrouter/<id>#<thinking>". No saved session, no context files, skills, extensions,
        # MCP or prompt templates; --mode json puts every event (with per-message usage) in dev.log.
        name, _, effort = model.partition("#")
        if pi_mlx_model(model):
            # mlx_lm.server applies its CLI --model/--adapter-path only for the literal "default_model" id
            # (ModelProvider._model_map/_adapter_map); pi's models.json entry uses that alias (setup_pi_home),
            # so the CLI flag must name it too.
            name = f"mlx/{MLX_SERVED_ID}"
        cmd = ["pi", "-p", "--mode", "json", "--model", name]
        if effort:
            cmd += ["--thinking", effort]
        return cmd + [
            "--no-session",
            "--no-context-files",
            "--no-skills",
            "--no-extensions",
            "--no-mcp",
            "--no-prompt-templates",
            "--no-themes",
            prompt,
        ]
    elif tool == "codex":
        # model may carry a reasoning effort: "gpt-x#high". Codex's own sandbox is off
        # because the run is already wrapped in sandbox-exec (they cannot nest).
        name, _, effort = model.partition("#")
        cmd = [
            "codex",
            "--search",
            "exec",
            "--skip-git-repo-check",
            "--dangerously-bypass-approvals-and-sandbox",
            "--ignore-user-config",
            "--ignore-rules",
            "--json",
            "-m",
            name,
            "-c",
            "tools.web_search=true",
        ]
        if effort:
            cmd += ["-c", f'model_reasoning_effort="{effort}"']
        if is_resume and resume_session_id:
            cmd += ["resume", resume_session_id]
        return cmd + [prompt]
    elif tool == "claude":
        name, _, effort = model.partition("#")
        cmd = [
            "claude",
            "--model",
            name,
            "--dangerously-skip-permissions",
            "--setting-sources",
            "project",
            "--strict-mcp-config",
            "--disable-slash-commands",
            "--output-format",
            "stream-json",
            "--verbose",
            "--include-partial-messages",
        ]
        if is_resume and resume_session_id:
            cmd += ["--resume", resume_session_id]
        else:
            cmd.append("--no-session-persistence")
        if effort:
            cmd += ["--effort", effort]
        return cmd + ["-p", prompt]
    elif tool == "vibe":
        ws = workspace if workspace is not None else Path("<workspace>")
        home = tool_home if tool_home is not None else CODE_ROOT / "devrun"
        return [
            str(PROJECT_ROOT / ".venv" / "bin" / "python"),
            str(home / "acp_client.py"),
            "--vibe-bin",
            VIBE_ACP,
            "--workspace",
            str(ws),
            "--log",
            str(ws / "acp.jsonl"),
            "--usage-out",
            str(ws / ".vibe_usage.json"),
            "--stderr",
            str(ws / ".vibe_stderr.log"),
            "--model",
            model,
            "--task-text",
            prompt,
            "--prompt-timeout",
            str(max(1, int(wall_minutes * 60)) + 120),
        ]
    else:
        raise ValueError(f"Unsupported tool: {tool}")


def format_cmd_display(cmd: list[str]) -> str:
    formatted = []
    for arg in cmd:
        if " " in arg or "\n" in arg or '"' in arg or "'" in arg:
            escaped = arg.replace('"', '\\"')
            formatted.append(f'"{escaped}"')
        else:
            formatted.append(arg)
    return " ".join(formatted)


def main() -> int:
    parser = argparse.ArgumentParser(description="Developer Runner")
    parser.add_argument(
        "--tool",
        required=True,
        choices=["agy", "opencode", "codex", "claude", "pi", "vibe", "muse"],
        help="Agent tool",
    )
    parser.add_argument("--model", required=True, help="Model name")
    parser.add_argument(
        "--game", required=True, choices=DEVELOPMENT_GAMES, help="Game name"
    )
    parser.add_argument(
        "--condition", choices=[OPEN_METHOD_CONDITION], help=argparse.SUPPRESS
    )
    parser.add_argument("--attempt", required=True, help="Attempt index (e.g. 1 or a1)")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the launch command. Use a separate --runs-dir to prepare a new workspace.",
    )
    parser.add_argument(
        "--fake-cmd",
        default=None,
        help="Shell command to run instead of agent CLI (for testing)",
    )
    parser.add_argument(
        "--wall-minutes",
        type=float,
        default=None,
        help="Override wall clock budget in minutes",
    )
    parser.add_argument(
        "--wall-seconds",
        type=float,
        default=None,
        help="Override wall clock budget in seconds",
    )
    parser.add_argument(
        "--move-time",
        type=float,
        default=None,
        help="Override per-move time limit in seconds (default: config.toml)",
    )
    parser.add_argument(
        "--grace-seconds",
        type=float,
        default=None,
        help="Override grace period in seconds",
    )
    parser.add_argument("--runs-dir", default="runs", help="Base directory for runs")
    parser.add_argument(
        "--wasm",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Score an arena WASM bot (playable in a browser) instead of bot.py. Default: on for every "
        "game in submissions/games.toml; --no-wasm builds a Python bot as before",
    )
    parser.add_argument(
        "--isolation",
        choices=list(isolation.BACKEND_NAMES),
        default=None,
        help="Process-isolation backend (default: $BENCH_ISOLATION or auto; auto fails closed "
        "when no sandbox is available)",
    )
    parser.add_argument(
        "--unsafe-no-sandbox",
        action="store_true",
        help="Run the agent WITHOUT isolation (unsafe; recorded as isolation.unsafe in run.json)",
    )
    parser.add_argument(
        "--no-sandbox",
        action="store_true",
        help="Deprecated alias of --unsafe-no-sandbox",
    )
    parser.add_argument(
        "--no-gpu",
        action="store_true",
        help="Deny the sandboxed agent GPU (Metal) access; the run records BENCH_ALLOW_GPU=0",
    )
    parser.add_argument(
        "--token-cap-usd",
        default=None,
        help="Optional historical token cap in USD at API list price, or 'none'. "
        "New runs default to resource-only accounting (wall, CPU, memory and logged GPU), "
        "ignoring config token allowances; pass an explicit value only for a capped experiment",
    )
    parser.add_argument(
        "--cpu-seconds",
        type=float,
        default=None,
        help="CPU-core-seconds cap for everything the agent runs (default: config [budget])",
    )
    parser.add_argument(
        "--gpu-seconds",
        type=float,
        default=None,
        help="Optional GPU-seconds cap for sampled Metal GPU clients (default: config [budget], else logged only)",
    )
    parser.add_argument(
        "--max-cores",
        type=float,
        default=None,
        help="Cores the agent's processes and owned model sidecar may use at once "
        "(default: common/resource_caps.toml rules, else none)",
    )
    parser.add_argument(
        "--mem-cap-gb",
        type=float,
        default=None,
        help="Memory cap in GB for the agent's processes and owned model sidecar together "
        "(default: common/resource_caps.toml rules)",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Continue an existing interrupted/quota-stopped workspace using its remaining wall time",
    )
    parser.add_argument(
        "--agent-cmd", default=None, help=argparse.SUPPRESS
    )  # alias of --fake-cmd (testing)

    args = parser.parse_args()
    if args.wasm is None and not args.resume:
        args.wasm = arena_supports(args.game)
    if args.wasm and not arena_supports(args.game):
        parser.error(f"--wasm: the WASM arena does not support {args.game}")
    if args.agent_cmd is not None and args.fake_cmd is None:
        args.fake_cmd = args.agent_cmd

    allow_gpu = not args.no_gpu

    # Determine attempt key (e.g. a1)
    att_str = str(args.attempt).strip()
    if att_str.startswith("a"):
        att_num = int(att_str[1:])
        att_key = att_str
    else:
        att_num = int(att_str)
        att_key = f"a{att_num}"

    # Per-build caps on cores at once and memory (common/resources.py; owner, 23 Nov 2026).
    max_cores, mem_cap_gb, caps_source = resolve_caps(
        args.runs_dir, att_num, args.max_cores, args.mem_cap_gb
    )
    caps = None

    pi_usage_before = None
    pi_local_id = pi_local_model(args.model) if args.tool == "pi" else None
    mlx_model_id = pi_mlx_model(args.model) if args.tool == "pi" else None
    pi_is_local = pi_local_id is not None or mlx_model_id is not None
    litert_guard = None
    litert_command_args = None
    mlx_guard = None
    mlx_command_args = None
    mlx_adapter_path = None
    if args.tool == "pi" and args.fake_cmd is None:
        if not pi_model_ok(args.model):
            sys.stderr.write(
                "Error: pi runs take OpenRouter free models (openrouter/<id>:free), local LiteRT models "
                f"(litert/<id>) or local MLX models (mlx/<id>), got {args.model!r}\n"
            )
            return 2
        if pi_local_id is not None:
            # Local route: no OpenRouter account or PI_STOP guards. The runner starts and owns the sidecar later,
            # after the workspace and ProcLedger exist, so all of its resources belong to this run.
            litert_guard = {
                "base_url": LITERT_BASE_URL if args.dry_run else None,
                "server_pid": None,
                "model": pi_local_id,
                "owned_by_runner": True,
                "models_available": None,
            }
            if not args.dry_run:
                litert_command_args = litert_command()
                if litert_command_args is None:
                    sys.stderr.write(
                        "Error: local LiteRT-LM needs BENCH_LITERT_LM (or litert-lm on PATH) and "
                        f"a readable config (default {LITERT_CONFIG}; override with BENCH_LITERT_CONFIG)\n"
                    )
                    return 3
        elif mlx_model_id is not None:
            # Local MLX route: no OpenRouter account or PI_STOP guards. The runner starts and owns the
            # mlx_lm.server sidecar later, after the workspace and ProcLedger exist (as for LiteRT above).
            try:
                mlx_adapter_path = _mlx_adapter_path(mlx_model_id)
            except (OSError, ValueError) as e:
                sys.stderr.write(f"Error: cannot read the local MLX config: {e}\n")
                return 3
            mlx_guard = {
                "base_url": MLX_BASE_URL if args.dry_run else None,
                "server_pid": None,
                "model": mlx_model_id,
                "served_model": MLX_SERVED_ID,
                "adapter_path": mlx_adapter_path,
                "owned_by_runner": True,
                "models_available": None,
            }
            if not args.dry_run:
                binary = mlx_server_binary()
                if not Path(binary).is_file():
                    sys.stderr.write(
                        f"Error: local MLX needs {MLX_SERVER_ENV} (or mlx_lm.server on PATH / "
                        f"~/.local/bin/mlx_lm.server), got {binary!r}\n"
                    )
                    return 3
                try:
                    # Validate the catalog resolves now; the port (hence the real argv) is chosen at spawn.
                    mlx_command(mlx_model_id, 0, adapter_path=mlx_adapter_path)
                except (OSError, ValueError, KeyError) as e:
                    sys.stderr.write(
                        f"Error: cannot build the local MLX server command for {mlx_model_id!r}: {e}\n"
                    )
                    return 3
                mlx_command_args = True
        elif not args.dry_run:
            if PI_STOP.exists():
                sys.stderr.write(
                    f"Error: pi runs are stopped ({PI_STOP}: {PI_STOP.read_text().strip()[-300:]})\n"
                )
                return 3
            base, pi_usage_before = pi_baseline(), openrouter_account_usage()
            if base is None or pi_usage_before is None:
                sys.stderr.write(
                    "Error: OpenRouter account usage or its baseline could not be read; not starting a pi run\n"
                )
                return 3
            if pi_usage_before > base:
                pi_stop(
                    f"account usage {pi_usage_before} above baseline {base} before a pi run"
                )
                sys.stderr.write(
                    "Error: OpenRouter account usage rose above the baseline; all pi runs stopped\n"
                )
                return 3

    # Agent slug
    agent = slugify_agent(args.tool, args.model)

    # Base workspace path
    runs_base = Path(args.runs_dir)
    if not runs_base.is_absolute():
        runs_base = PROJECT_ROOT / runs_base

    workspace = runs_base / agent / args.game / OPEN_METHOD_CONDITION / att_key

    # Budgets (unified config keys)
    cfg = load_config()
    build_config = get_condition_config(OPEN_METHOD_CONDITION, cfg)
    if args.wall_seconds is not None:
        wall_budget_s = float(args.wall_seconds)
        wall_min = wall_budget_s / 60.0
    elif args.wall_minutes is not None:
        wall_min = float(args.wall_minutes)
        wall_budget_s = wall_min * 60.0
    else:
        wall_budget_s = float(build_config["budget_seconds"])
        wall_min = wall_budget_s / 60.0

    if not math.isfinite(wall_budget_s) or wall_budget_s <= 0:
        parser.error(
            f"wall budget must be a positive finite number, got {wall_budget_s!r}"
        )

    grace_s = float(args.grace_seconds) if args.grace_seconds is not None else 60.0
    if not math.isfinite(grace_s) or grace_s < 0:
        parser.error(
            f"--grace-seconds must be a non-negative finite number, got {grace_s!r}"
        )

    budget_cfg = cfg.get("budget", {})
    prices = cfg.get("prices", {})
    # Optional cumulative CPU-core-seconds cap. Unset or 0 disables the separate cumulative CPU kill switch:
    # the run runs for the full wall clock bounded by live core/memory caps (CPU usage is still metered & logged).
    cpu_cap_raw = (
        args.cpu_seconds
        if args.cpu_seconds is not None
        else budget_cfg.get("cpu_core_seconds")
    )
    if (
        cpu_cap_raw is None
        or str(cpu_cap_raw).strip().lower() in ("", "none", "off")
        or float(cpu_cap_raw) == 0.0
    ):
        cpu_cap_s: float | None = None
    else:
        cpu_cap_s = float(cpu_cap_raw)
        if not math.isfinite(cpu_cap_s) or cpu_cap_s < 0:
            parser.error(
                f"--cpu-seconds must be a non-negative finite number (0 disables), got {cpu_cap_raw!r}"
            )
    gpu_cap_raw = (
        args.gpu_seconds
        if args.gpu_seconds is not None
        else budget_cfg.get("gpu_core_seconds")
    )
    gpu_cap_s = (
        None
        if gpu_cap_raw is None
        or str(gpu_cap_raw).strip().lower() in ("", "none", "off")
        else float(gpu_cap_raw)
    )
    if gpu_cap_s is not None and (not math.isfinite(gpu_cap_s) or gpu_cap_s <= 0):
        parser.error(
            f"--gpu-seconds must be a positive finite number, got {gpu_cap_s!r}"
        )
    meter_default_s = float(build_config["meter_budget_core_seconds"])
    if cpu_cap_s is None:
        cpu_budget_s = max(
            meter_default_s, wall_budget_s * (max_cores or os.cpu_count() or 6)
        )
    else:
        meter_s = (
            cpu_cap_s
            if args.cpu_seconds is not None and cpu_cap_s > meter_default_s
            else meter_default_s
        )
        cpu_budget_s = min(meter_s, cpu_cap_s)
    try:
        # Owner, 19 Dec 2026: new builds are bounded by wall/CPU/memory/GPU resources, not a token-price stop.
        # Explicit capped and uncapped historical modes remain available through --token-cap-usd.
        token_cap_usd, token_cap_equiv, token_cap_basis = resolve_run_token_cap(
            args.token_cap_usd, budget_cfg, args.model, prices
        )
    except ValueError as e:
        parser.error(str(e))
    resource_only = token_cap_basis == "resources"
    cpu_sample_s = float(budget_cfg.get("cpu_sample_s", 0.1))
    scan_s = float(budget_cfg.get("escape_scan_s", 1.0))
    gpu_sample_s = float(budget_cfg.get("gpu_sample_s", 1.0))

    # Game metadata for the task text.
    game_info = GAME_INFO[args.game]
    family = game_info["family"]
    game_string = game_info["game_string"]
    java_pkg = game_info.get("java_pkg", family)
    game_limits = get_game_limits(args.game, cfg)
    if args.move_time is not None:
        if args.move_time <= 0:
            parser.error("--move-time must be positive")
        game_limits["move_time_s"] = float(args.move_time)
    move_time_s = float(game_limits["move_time_s"])
    init_time_s = float(game_limits["init_time_s"])
    # Games with native_code let the bot import a Rust extension built in the workspace.
    native_code = bool(game_info.get("native_code"))
    # One template and one starter per engine.
    engine = engine_of(args.game)
    adapter = get_adapter(args.game)
    if not adapter.seat_view_supported:
        sys.stderr.write(
            f"Error: {args.game} has no seat view (hidden information cannot be resampled); "
            "it is kept out of new runs.\n"
        )
        return 1
    template_path = CODE_ROOT / "devrun" / "templates" / f"{engine}.md"
    if not template_path.is_file():
        sys.stderr.write(f"Error: Template not found at {template_path}\n")
        return 1
    starter_path = CODE_ROOT / "devrun" / "starters" / f"{engine}.py"
    if not starter_path.is_file():
        sys.stderr.write(f"Error: Starter bot not found at {starter_path}\n")
        return 1

    total_wall_budget_s = wall_budget_s
    prior_wall_s = 0.0
    prior_cpu_s = 0.0
    prior_gpu_s = 0.0
    prior_sessions: list[dict] = []
    prior_data: dict = {}
    resume_session_id: str | None = None
    preserved_home_name: str | None = None
    is_resume = bool(args.resume)
    if is_resume:  # a run keeps the deliverable it started with
        started_with_wasm = (workspace / "wasm").is_dir()
        if args.wasm is not None and args.wasm != started_with_wasm:
            parser.error("--resume: --wasm / --no-wasm differs from the original run")
        args.wasm = started_with_wasm

    if is_resume:
        if not workspace.is_dir():
            parser.error(f"--resume requires an existing workspace: {workspace}")
        prior_run_path = workspace / "run.json"
        if prior_run_path.is_file():
            try:
                prior_data = json.loads(prior_run_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                prior_data = {}
        prior_resume = prior_data.get("resume") or {}
        prior_budget = prior_data.get("budget") or {}
        prior_used = prior_data.get("budget_used") or {}
        prior_status_snap: dict = {}
        status_snap_path = workspace / ".budget_status.json"
        if not prior_data and status_snap_path.is_file():
            try:
                prior_status_snap = json.loads(
                    status_snap_path.read_text(encoding="utf-8")
                )
            except (OSError, ValueError):
                prior_status_snap = {}
        if prior_budget.get("wall_seconds"):
            total_wall_budget_s = float(prior_budget["wall_seconds"])
        elif (workspace / ".budget").is_file():
            try:
                total_wall_budget_s = float((workspace / ".budget").read_text().strip())
            except (OSError, ValueError):
                pass

        if prior_resume.get("elapsed_wall_s") is not None:
            prior_wall_s = float(prior_resume["elapsed_wall_s"])
        elif prior_used.get("wall_s") is not None:
            prior_wall_s = float(prior_used["wall_s"])
        elif (workspace / ".start").is_file():
            try:
                st0 = float((workspace / ".start").read_text().strip())
                snap_end = prior_status_snap.get("updated")
                log_mtime = (
                    (workspace / "dev.log").stat().st_mtime
                    if (workspace / "dev.log").is_file()
                    else 0.0
                )
                end_hint = max(float(snap_end or 0.0), log_mtime) or time.time()
                prior_wall_s = max(0.0, min(total_wall_budget_s, end_hint - st0))
            except (OSError, ValueError):
                prior_wall_s = 0.0

        prior_cpu_s = float(
            prior_resume.get("prior_cpu_s")
            or prior_used.get("cpu_s")
            or prior_status_snap.get("cpu_used_s")
            or 0.0
        )
        prior_gpu_s = float(
            prior_resume.get("prior_gpu_s")
            or prior_used.get("gpu_s")
            or prior_status_snap.get("gpu_s")
            or 0.0
        )
        prior_sessions = list(prior_data.get("sessions") or [])
        if not prior_sessions and prior_data:
            prior_sessions = [
                {
                    "session": 1,
                    "start": prior_data.get("start"),
                    "end": prior_data.get("end"),
                    "wall_s": round(prior_wall_s, 3),
                    "cpu_s": round(prior_cpu_s, 2),
                    "gpu_s": round(prior_gpu_s, 2),
                    "exit_code": prior_data.get("exit_code"),
                    "status": prior_data.get("status"),
                }
            ]
        prior_log_text = (
            (workspace / "dev.log").read_text(errors="replace")
            if (workspace / "dev.log").is_file()
            else ""
        )
        resume_session_id = prior_resume.get("conversation_id") or extract_session_id(
            args.tool, prior_log_text
        )
        preserved_home_name = prior_resume.get("tool_home")
        if not preserved_home_name and args.tool in (
            "agy",
            "codex",
            "opencode",
            "pi",
            "vibe",
        ):
            pref = f"_{args.tool}_home_{workspace.name}_"
            cands = sorted(
                (
                    p
                    for p in workspace.parent.iterdir()
                    if p.is_dir() and p.name.startswith(pref)
                ),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            if cands:
                preserved_home_name = cands[0].name

        remaining_wall_s = max(0.0, total_wall_budget_s - prior_wall_s)
        if remaining_wall_s < 30.0:
            sys.stderr.write(
                f"Workspace {workspace} has only {remaining_wall_s:.1f}s wall time left; skipping resume.\n"
            )
            return 0
        wall_budget_s = remaining_wall_s
        wall_min = wall_budget_s / 60.0

    # Only pass CLI --resume <id> if the preserved tool home that stores that conversation still exists.
    preserved_home_path = (
        workspace.parent / preserved_home_name
        if (
            is_resume
            and preserved_home_name
            and (workspace.parent / preserved_home_name).is_dir()
        )
        else None
    )
    cli_resume_id = (
        resume_session_id
        if (
            is_resume
            and resume_session_id
            and (preserved_home_path is not None or args.tool == "claude")
        )
        else None
    )

    unsafe_no_sandbox = args.unsafe_no_sandbox or args.no_sandbox
    # Fail closed: without an available backend the run never starts unsandboxed unless the operator
    # explicitly opted into the unsafe passthrough. Checked before the workspace is created, so a refused
    # run leaves nothing behind.
    isolation_backend = None
    if not args.dry_run:
        try:
            isolation_backend = isolation.select_backend(
                "none" if unsafe_no_sandbox else args.isolation,
                allow_unsafe=unsafe_no_sandbox,
            )
        except isolation.IsolationUnavailable as e:
            sys.stderr.write(f"Error: {e}\n")
            return 2
        if gpu_cap_s is not None and sys.platform.startswith("linux"):
            parser.error(
                "GPU time cannot be metered on Linux: drop the GPU-seconds cap"
            )

    isolation_desc: dict = {}
    prior_isolation: list[dict] = []
    if isolation_backend is not None:
        isolation_desc = session_isolation(isolation_backend)
        if is_resume:
            prior_isolation = prior_session_isolation(
                prior_data, isolation_log_path(workspace)
            )
            differing = [
                r for r in prior_isolation if isolation_differs(r, isolation_desc)
            ]
            if differing:
                sys.stderr.write(
                    f"*** ISOLATION CHANGED on --resume of {workspace} ***\n"
                    f"  earlier session: backend={differing[0].get('backend', 'not recorded')}, "
                    f"unsafe={bool(differing[0].get('unsafe'))}\n"
                    f"  this session:    backend={isolation_desc.get('backend')}, "
                    f"unsafe={bool(isolation_desc.get('unsafe'))}\n"
                )
                if not unsafe_no_sandbox:
                    sys.stderr.write(
                        "Error: refusing to resume. Resume with the earlier isolation, or pass "
                        "--unsafe-no-sandbox to accept a run recorded as unsafe.\n"
                    )
                    return 2

    launch_cmd = build_launch_cmd(
        args.tool,
        args.model,
        wall_min,
        workspace=workspace,
        is_resume=is_resume,
        resume_session_id=cli_resume_id,
    )
    if (
        args.dry_run
        and not is_resume
        and runs_base.resolve() == (PROJECT_ROOT / "runs").resolve()
    ):
        print(format_cmd_display(launch_cmd))
        return 0
    if not is_resume:
        try:
            workspace.mkdir(parents=True, exist_ok=not args.dry_run)
        except FileExistsError:
            parser.error(f"Workspace already exists: {workspace}")

    python_bin = str(PROJECT_ROOT / ".venv" / "bin" / "python")
    workspace_dir = str(workspace.resolve())

    templates = jinja2.Environment(loader=jinja2.FileSystemLoader(template_path.parent))
    jinja_tmpl = templates.get_template(template_path.name)
    rendered_task = jinja_tmpl.render(
        game=args.game,
        game_string=game_string,
        family=family,
        java_pkg=java_pkg,
        wall_minutes=int(total_wall_budget_s / 60)
        if (total_wall_budget_s / 60).is_integer()
        else round(total_wall_budget_s / 60, 2),
        cpu_cap_minutes=(
            None
            if cpu_cap_s is None
            else (
                int(cpu_cap_s / 60)
                if (cpu_cap_s / 60).is_integer()
                else round(cpu_cap_s / 60, 2)
            )
        ),
        token_cap_usd=(f"{token_cap_usd:.2f}" if token_cap_usd is not None else None),
        gpu_cap_s=gpu_cap_s,
        resource_only=resource_only,
        litert_local=pi_local_id is not None,
        mlx_local=mlx_model_id is not None,
        workspace_dir=workspace_dir,
        python_bin=python_bin,
        repo_root=str(CODE_ROOT),
        project_root=str(PROJECT_ROOT),
        rules_dir=str(adapter.rules_paths()[0])
        if engine == "openspiel" and adapter.rules_paths()[0].is_dir()
        else None,
        move_time_s=move_time_s,
        init_time_s=init_time_s,
        native_code=native_code,
        max_submission_mib=f"{build_config['max_submission_bytes'] / (1024 * 1024):g}",
        max_cores=(
            int(max_cores) if max_cores and float(max_cores).is_integer() else max_cores
        ),
        mem_cap_gb=(
            int(mem_cap_gb)
            if mem_cap_gb and float(mem_cap_gb).is_integer()
            else mem_cap_gb
        ),
        ncpu=os.cpu_count(),
    )
    if args.wasm:
        from devrun import wasm_target  # needs wasmtime, which only --wasm runs do

        wasm_dir = wasm_target.bot_dir(Path(workspace_dir), args.game)
        rendered_task += templates.loader.load(templates, "wasm.md").render(
            game=args.game,
            wasm_dir=str(wasm_dir),
            sdk_dir=str(CODE_ROOT.parent / "submissions" / "wasm_sdk"),
            workspace_dir=workspace_dir,
            python_bin=python_bin,
            move_time_s=move_time_s,
        )
    if not is_resume or not (workspace / "TASK.md").is_file():
        (workspace / "TASK.md").write_text(rendered_task)
    if args.wasm and not is_resume:
        wasm_target.prepare(Path(workspace_dir), args.game)

    starter_bytes = starter_path.read_bytes()
    if not is_resume:
        shutil.copyfile(starter_path, workspace / "bot.py")
        if native_code:
            shutil.copytree(
                CODE_ROOT / "devrun" / "starters" / "rust_native",
                workspace / "native_template",
                ignore=shutil.ignore_patterns(
                    "target", ".native_target", "__pycache__", "*.so", "*.dylib"
                ),
            )
            manifest = workspace / "native_template" / "Cargo.toml"
            # Local path dependencies must follow this checkout, including spaces.
            manifest.write_text(
                manifest.read_text().replace("__BENCH_ROOT__", str(CODE_ROOT))
            )
    elif not (workspace / "bot.py").is_file():
        shutil.copyfile(starter_path, workspace / "bot.py")

    # Write .condition, .start, .budget
    (workspace / ".condition").write_text(f"{OPEN_METHOD_CONDITION}\n")
    now_epoch = time.time()
    (workspace / ".start").write_text(f"{now_epoch:.3f}\n")
    (workspace / ".cpu_budget").write_text(f"{cpu_budget_s}\n")
    (workspace / ".budget").write_text(f"{wall_budget_s:.3f}\n")

    # Status file and the agent-visible budget scripts.
    status_path = workspace / ".budget_status.json"
    status_path.write_text(
        json.dumps(
            {
                "cpu_cap_s": cpu_cap_s,
                "cpu_used_s": 0.0,
                "token_cap_usd": token_cap_usd,
                "token_usage_live": False,
                "token_mode": "pending",
                "cost_usd": None,
                "tokens": None,
                "gpu_s": 0.0,
                "gpu_cap_s": gpu_cap_s,
            }
        )
        + "\n"
    )
    script = BUDGET_LEFT_SH.replace("__PY__", python_bin)
    (workspace / ".budget_left.py").write_text(BUDGET_LEFT_PY)
    for name in ("budget_left.sh", "time_left.sh"):
        (workspace / name).write_text(script)
        (workspace / name).chmod(0o755)

    if args.dry_run:
        print(format_cmd_display(launch_cmd))
        return 0

    if args.wasm and not is_resume:
        # The random starter is a valid entry from the first minute; a missing Rust target fails here.
        wasm_target.build_starter(Path(workspace_dir), args.game)

    # Read once, before the agent starts: the harness version that builds this run.
    harness = harness_provenance(CODE_ROOT)

    if args.no_sandbox:
        print(
            "WARNING: --no-sandbox is deprecated; use --unsafe-no-sandbox",
            file=sys.stderr,
        )
    sandboxed = isolation_backend.name != "none"
    isolation_records = list(prior_isolation)
    if isolation_desc not in isolation_records:
        isolation_records.append(isolation_desc)
    isolation_log_path(workspace).write_text(json.dumps(isolation_records) + "\n")
    sock_path = workspace / ".eval.sock"
    if sock_path.exists():
        try:
            sock_path.unlink()
        except OSError:
            pass

    # Everything the runner starts and reaps (agent, eval server, local LiteRT sidecar) ends up in its
    # RUSAGE_CHILDREN: the exact end-of-run CPU figure. Measuring helpers (ioreg) are reaped with wait4 and subtracted.
    ru0 = resource.getrusage(resource.RUSAGE_CHILDREN)
    run_marker = ("BENCH_RUN_ID", uuid.uuid4().hex)
    ledger = ProcLedger(workspace, run_marker)
    gpu = GpuLog()
    litert_proc = None
    litert_log_f = None
    litert_base_url = None
    litert_models_end = None
    litert_cpu_exact = None
    mlx_proc = None
    mlx_log_f = None
    mlx_base_url = None
    mlx_models_end = None
    mlx_cpu_exact = None
    local_start_wall = (
        time.time()
        if litert_command_args is not None or mlx_command_args is not None
        else None
    )

    # Eval server output goes to a log beside the workspace (a "_" name, so leagues ignore it). It used to be piped
    # and never read, so a server that died mid-run left no trace (TAG shake-down, 17 Nov).
    server_log_path = workspace.parent / f"_eval_server_{workspace.name}.log"
    server_log_f = open(server_log_path, "ab")
    server_restarts = 0

    def start_server():
        server_cmd = [
            python_bin,
            str(CODE_ROOT / "harness" / "eval_server.py"),
            "--socket",
            str(sock_path),
            "--workspace",
            str(workspace),
            "--game",
            args.game,
        ]
        if args.move_time is not None:
            server_cmd += ["--move-time", str(move_time_s)]
        sp = subprocess.Popen(
            server_cmd,
            stdout=server_log_f,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
            # The eval server is a referee: it gets the operator's isolation choice (and strips it from bots).
            # With a core cap, it plays at most that many games at once.
            env={
                **os.environ,
                **({isolation.ENV_UNSAFE: "1"} if unsafe_no_sandbox else {}),
                **({isolation.ENV_ISOLATION: args.isolation} if args.isolation else {}),
                **(
                    {"BENCH_EVAL_MAX_WORKERS": str(max(1, int(max_cores)))}
                    if max_cores
                    else {}
                ),
            },
        )
        ledger.add_root(sp.pid, "server")
        return sp

    server_proc = start_server()
    server_started_at = time.time()

    # Wait for the workspace match socket before starting the agent.
    t_sock = time.time()
    while time.time() - t_sock < 60.0:
        if sock_path.exists() or server_proc.poll() is not None:
            break
        time.sleep(0.05)
    # The socket appears before the server has finished importing the engine: wait until it idles (CPU growth
    # under 0.03 s per 0.3 s, at most 30 s), so its start-up is not charged to the agent.
    prev_cpu, t_idle = -1.0, time.time()
    while time.time() - t_idle < 30.0 and server_proc.poll() is None:
        ledger.sample()
        cur = sum(n.own + n.child for n in ledger.nodes.values() if n.role == "server")
        if prev_cpu >= 0 and cur - prev_cpu < 0.03:
            break
        prev_cpu = cur
        time.sleep(0.3)
    ledger.set_server_baseline()

    codex_home = None
    tool_home = None  # opencode / pi / agy private home (beside the workspace, removed at the end unless resumable)
    keep_tool_home = False
    muse_tmp = None  # muse's temp root, which must sit outside the checkout (removed at the end)
    proc = None
    wall_watchdog = None
    wall_watchdog_done = threading.Event()
    if threading.current_thread() is threading.main_thread():
        for sig in (signal.SIGTERM, signal.SIGHUP):
            if (
                signal.getsignal(sig) is not signal.SIG_IGN
            ):  # keep nohup's ignored SIGHUP ignored
                signal.signal(sig, _exit_on_signal)
    for name in scrub_dead_tool_homes(workspace.parent):
        sys.stderr.write(f"scrubbed login copies from leftover tool home {name}\n")
    try:
        if litert_command_args is not None and (max_cores or mem_cap_gb):
            # Start enforcement before model loading so startup memory and cores count too.
            caps = ResourceCaps(max_cores, mem_cap_gb, workspace / ".resource_caps.log")
            caps.start()
        if mlx_command_args is not None and caps is None and (max_cores or mem_cap_gb):
            # Start enforcement before model loading so startup memory and cores count too.
            caps = ResourceCaps(max_cores, mem_cap_gb, workspace / ".resource_caps.log")
            caps.start()
        if litert_command_args is not None:
            executable, config = litert_command_args
            litert_base_url, port = litert_ephemeral_endpoint()
            litert_log_path = workspace.parent / f"_litert_{workspace.name}.log"
            litert_log_f = open(litert_log_path, "ab")
            litert_proc = subprocess.Popen(
                [
                    executable,
                    "serve",
                    "--config",
                    str(config),
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                ],
                cwd=str(PROJECT_ROOT),
                stdout=litert_log_f,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                start_new_session=True,
            )
            ledger.add_root(litert_proc.pid, "model_server")
            litert_guard.update(
                {
                    "base_url": litert_base_url,
                    "server_pid": litert_proc.pid,
                    "executable": executable,
                    "config": str(config),
                }
            )
            startup_gpu_tick = Sampler(gpu_sample_s)

            def sample_litert_startup():
                ledger.sample()
                if caps is not None:
                    caps.set_members(ledger.nodes.values())
                if startup_gpu_tick.due():
                    gpu.sample(set(ledger.live_pids()))

            listed = wait_for_litert(
                litert_proc, litert_base_url, on_poll=sample_litert_startup
            )
            sample_litert_startup()
            if listed is None or pi_local_id not in listed:
                sys.stderr.write(
                    f"Error: runner-owned LiteRT-LM sidecar at {litert_base_url} serves {listed}, "
                    f"not {pi_local_id!r}; see {litert_log_path}\n"
                )
                return 3
            if cpu_cap_s is not None and ledger.total >= cpu_cap_s:
                sys.stderr.write(
                    "Error: LiteRT sidecar startup reached the CPU cap before the agent launched\n"
                )
                return 3
            if gpu_cap_s is not None and gpu.seconds() >= gpu_cap_s:
                sys.stderr.write(
                    "Error: LiteRT sidecar startup reached the GPU cap before the agent launched\n"
                )
                return 3
            litert_guard["startup"] = {
                "wall_s": round(time.time() - local_start_wall, 3),
                "cpu_s_ledger": round(ledger.by_role.get("model_server", 0.0), 3),
                "gpu_s_sampled": round(
                    sum(
                        seconds
                        for (pid, _), (_, seconds) in gpu.best.items()
                        if pid == litert_proc.pid
                    ),
                    3,
                ),
                "peak_mem_gb_by_role": (
                    caps.summary().get("peak_mem_gb_by_role")
                    if caps is not None
                    else None
                ),
            }
            litert_guard["models_available"] = listed
        if mlx_command_args is not None:
            mlx_base_url, port = local_ephemeral_endpoint()
            mlx_log_path = workspace.parent / f"_mlx_{workspace.name}.log"
            mlx_log_f = open(mlx_log_path, "ab")
            cmd = mlx_command(mlx_model_id, port, adapter_path=mlx_adapter_path)
            resolved_model = cmd[cmd.index("--model") + 1]
            server_env = None
            if Path(resolved_model).is_dir():
                # Weights are a local snapshot directory: keep the server off the hub entirely.
                server_env = {**os.environ, "HF_HUB_OFFLINE": "1"}
            mlx_proc = subprocess.Popen(
                cmd,
                cwd=str(PROJECT_ROOT),
                env=server_env,
                stdout=mlx_log_f,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                start_new_session=True,
            )
            ledger.add_root(mlx_proc.pid, "model_server")
            mlx_guard.update(
                {
                    "base_url": mlx_base_url,
                    "server_pid": mlx_proc.pid,
                    "executable": cmd[0],
                    "resolved_model": resolved_model,
                    "adapter_path": mlx_adapter_path,
                }
            )
            startup_gpu_tick = Sampler(gpu_sample_s)

            def sample_mlx_startup():
                ledger.sample()
                if caps is not None:
                    caps.set_members(ledger.nodes.values())
                if startup_gpu_tick.due():
                    gpu.sample(set(ledger.live_pids()))

            listed = wait_for_mlx(mlx_proc, mlx_base_url, on_poll=sample_mlx_startup)
            sample_mlx_startup()
            if listed is None:
                sys.stderr.write(
                    f"Error: runner-owned mlx_lm.server at {mlx_base_url} never answered /v1/models; "
                    f"see {mlx_log_path}\n"
                )
                return 3
            if Path(resolved_model).is_dir() and resolved_model not in listed:
                # A local --model path is always appended to /v1/models; its absence means a wrong server.
                # (A cold hf id may legitimately be unlisted: /v1/models scans the cache, and the server
                # resolves/downloads that id on load. The "default_model" alias is never listed.)
                sys.stderr.write(
                    f"Error: runner-owned mlx_lm.server at {mlx_base_url} serves {listed}, "
                    f"not the resolved model path {resolved_model!r}; see {mlx_log_path}\n"
                )
                return 3
            if cpu_cap_s is not None and ledger.total >= cpu_cap_s:
                sys.stderr.write(
                    "Error: MLX sidecar startup reached the CPU cap before the agent launched\n"
                )
                return 3
            if gpu_cap_s is not None and gpu.seconds() >= gpu_cap_s:
                sys.stderr.write(
                    "Error: MLX sidecar startup reached the GPU cap before the agent launched\n"
                )
                return 3
            mlx_guard["startup"] = {
                "wall_s": round(time.time() - local_start_wall, 3),
                "cpu_s_ledger": round(ledger.by_role.get("model_server", 0.0), 3),
                "gpu_s_sampled": round(
                    sum(
                        seconds
                        for (pid, _), (_, seconds) in gpu.best.items()
                        if pid == mlx_proc.pid
                    ),
                    3,
                ),
                "peak_mem_gb_by_role": (
                    caps.summary().get("peak_mem_gb_by_role")
                    if caps is not None
                    else None
                ),
            }
            mlx_guard["models_available"] = listed
        if args.tool == "codex":
            if preserved_home_path is not None:
                codex_home = preserved_home_path
                mark_tool_home(codex_home)
            else:
                codex_home = Path(
                    tempfile.mkdtemp(
                        prefix=f"_codex_home_{workspace.name}_", dir=workspace.parent
                    )
                )
                mark_tool_home(codex_home)
                setup_codex_home(codex_home)
        elif args.tool == "opencode":
            if preserved_home_path is not None:
                tool_home = preserved_home_path
                mark_tool_home(tool_home)
            else:
                tool_home = Path(
                    tempfile.mkdtemp(
                        prefix=f"_opencode_home_{workspace.name}_", dir=workspace.parent
                    )
                )
                mark_tool_home(tool_home)
                setup_opencode_home(tool_home)
        elif args.tool == "pi":
            if preserved_home_path is not None:
                tool_home = preserved_home_path
                mark_tool_home(tool_home)
                if mlx_model_id is not None:
                    # The sidecar restarted on a new ephemeral port; refresh the run-private pi config
                    # (models.json/settings.json/auth.json only — no session state is touched).
                    setup_pi_home(tool_home, args.model, mlx_base_url=mlx_base_url)
            else:
                tool_home = Path(
                    tempfile.mkdtemp(
                        prefix=f"_pi_home_{workspace.name}_", dir=workspace.parent
                    )
                )
                mark_tool_home(tool_home)
                setup_pi_home(
                    tool_home,
                    args.model,
                    litert_base_url=litert_base_url,
                    mlx_base_url=mlx_base_url,
                )
        elif args.tool == "agy":
            if preserved_home_path is not None:
                tool_home = preserved_home_path
                mark_tool_home(tool_home)
            else:
                tool_home = Path(
                    tempfile.mkdtemp(
                        prefix=f"_agy_home_{workspace.name}_", dir=workspace.parent
                    )
                )
                mark_tool_home(tool_home)
                setup_agy_home(tool_home, workspace)
        elif args.tool == "vibe":
            if preserved_home_path is not None:
                tool_home = preserved_home_path
                mark_tool_home(tool_home)
            else:
                tool_home = Path(
                    tempfile.mkdtemp(
                        prefix=f"_vibe_home_{workspace.name}_", dir=workspace.parent
                    )
                )
                mark_tool_home(tool_home)
                setup_vibe_home(tool_home, args.model)
            launch_cmd = build_launch_cmd(
                args.tool,
                args.model,
                wall_min,
                workspace=workspace,
                tool_home=tool_home,
                is_resume=is_resume,
                resume_session_id=cli_resume_id,
            )
        # Execute. A local run's wall budget includes loading its owned LiteRT sidecar.
        start_wall = local_start_wall if local_start_wall is not None else time.time()
        start_iso = datetime.now(UTC).astimezone().isoformat()
        (workspace / ".start").write_text(f"{start_wall:.3f}\n")

        log_path = workspace / "dev.log"

        if args.fake_cmd is not None:
            exec_cmd = ["/bin/sh", "-c", args.fake_cmd]
        else:
            exec_cmd = launch_cmd

        if sandboxed:
            readable_paths = [
                workspace,
                PROJECT_ROOT / ".venv",
                CODE_ROOT / "gameapi",
                CODE_ROOT / "devrun" / "meter.py",
                CODE_ROOT / "devrun" / "spar.py",
            ] + adapter.rules_paths()
            if args.wasm:
                readable_paths += wasm_target.read_paths(CODE_ROOT, args.game)
            writable_paths = [workspace]
            if codex_home is not None:
                readable_paths.append(codex_home)
                writable_paths.append(codex_home)
            if tool_home is not None:
                readable_paths.append(tool_home)
                writable_paths.append(tool_home)
            write_protected = None
            if native_code:
                # cargo reads the reference crates' workspace manifest (they inherit version and edition from
                # it), the helpers crate beside the rules crate, and the shared toolchain (cargo registry, rustup),
                # which it may not write.
                readable_paths += [
                    CODE_ROOT / "rust_games" / "Cargo.toml",
                    CODE_ROOT
                    / "rust_games"
                    / "reference"
                    / f"{game_info.get('crate', family)}_tools",
                ]
                write_protected = rust_toolchain_paths()
            exec_cmd = wrap_agent_command(
                backend=isolation_backend,
                tool=args.tool,
                cmd=exec_cmd,
                repo_root=PROJECT_ROOT,
                workspace=workspace,
                readable_paths=readable_paths,
                writable_paths=writable_paths,
                listable_dirs=[PROJECT_ROOT, CODE_ROOT, CODE_ROOT / "tag_games"]
                if engine == "tag"
                else [PROJECT_ROOT, CODE_ROOT, *([CODE_ROOT.parent] if args.wasm else [])],
                write_protected_paths=write_protected,
                allow_gpu=allow_gpu,
            )

        # Private temp directory per run (the sandbox closes /tmp and the shared per-user temp directory). muse is the
        # exception (17 Dec 2026): it creates a process-lifetime tool-output root inside TMPDIR and refuses one inside
        # the workspace or repository, so its root sits outside the checkout. ~/.cache is hidden, so the profile keeps
        # it readable and writable; the shared temp dirs the profile denies are not involved.
        if args.tool == "muse":
            muse_tmp = (
                Path.home()
                / ".cache"
                / "bench_muse_tmp"
                / f"{Path(workspace).name}_{uuid.uuid4().hex[:8]}"
            )
            run_tmp = muse_tmp
        else:
            run_tmp = Path(workspace).resolve() / ".tmp"
        run_tmp.mkdir(parents=True, exist_ok=True)
        env = {
            **agent_base_env(),
            "PWD": str(Path(workspace).resolve()),
            "TMPDIR": str(run_tmp) + "/",
            "TMP": str(run_tmp),
            "TEMP": str(run_tmp),
            "CLAUDE_CODE_TMPDIR": str(
                run_tmp
            ),  # claude otherwise insists on /tmp/claude-<uid>
            run_marker[0]: run_marker[1],
        }  # inherited by everything the agent starts: finds detached processes
        if codex_home is not None:
            env["CODEX_HOME"] = str(codex_home)
        if native_code:
            # cargo stays offline, builds into the workspace's .native_target/ (not part of the submission) with
            # at most 4 jobs, and links pyo3 against the benchmark Python. The cargo and rustup homes are named
            # explicitly, since agy runs get a private HOME.
            env.update(
                {
                    "CARGO_NET_OFFLINE": "true",
                    "CARGO_TARGET_DIR": str(
                        Path(workspace).resolve() / ".native_target"
                    ),
                    "CARGO_BUILD_JOBS": "4",
                    "PYO3_PYTHON": python_bin,
                    "CARGO_HOME": str(
                        Path(
                            os.environ.get("CARGO_HOME") or Path.home() / ".cargo"
                        ).resolve()
                    ),
                    "RUSTUP_HOME": str(
                        Path(
                            os.environ.get("RUSTUP_HOME") or Path.home() / ".rustup"
                        ).resolve()
                    ),
                }
            )
        apply_resource_env(env, max_cores, mem_cap_gb, allow_gpu=allow_gpu)
        if args.wasm:
            env.update(wasm_target.env(Path(workspace).resolve(), native_code))
        aux_dir = None
        if args.tool == "opencode" and tool_home is not None:
            env["XDG_DATA_HOME"] = str(tool_home / "data")
            env["XDG_STATE_HOME"] = str(tool_home / "state")
            aux_dir = tool_home / "data"
        elif args.tool == "pi" and tool_home is not None:
            env["PI_CODING_AGENT_DIR"] = str(tool_home)
            env["PI_CODING_AGENT_SESSION_DIR"] = str(tool_home / "sessions")
        elif args.tool == "agy" and tool_home is not None:
            env["HOME"] = str(tool_home)
        elif args.tool == "vibe" and tool_home is not None:
            env["HOME"] = str(tool_home)
            env["VIBE_HOME"] = str(tool_home)

        if args.tool == "vibe":
            live_tokens = VibeLiveTokens(
                args.model, prices, workspace / ".vibe_usage.json"
            )
        else:
            live_tokens = LiveTokens(
                args.tool, args.model, prices, log_path, codex_home, aux_dir
            )

        log_start_offset = (
            log_path.stat().st_size if (is_resume and log_path.is_file()) else 0
        )
        with open(log_path, "ab" if is_resume else "wb") as log_f:
            if is_resume:
                marker = {
                    "event": "resume",
                    "session": len(prior_sessions) + 1,
                    "prior_wall_s": round(prior_wall_s, 3),
                    "remaining_wall_s": round(wall_budget_s, 3),
                    "conversation_id": cli_resume_id,
                    "ts": start_iso,
                }
                log_f.write((json.dumps(marker) + "\n").encode("utf-8"))
                log_f.flush()
            proc = subprocess.Popen(
                exec_cmd,
                cwd=str(workspace),
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log_f,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        ledger.add_root(proc.pid, "agent", cli_root=True)
        if caps is None and (max_cores or mem_cap_gb):
            caps = ResourceCaps(max_cores, mem_cap_gb, workspace / ".resource_caps.log")
            caps.start()

        pgid = proc.pid
        kill_reason = None
        deadline = start_wall + wall_budget_s + grace_s
        deadline_signal_wall = None
        observed_processes = tuple(ledger.nodes)

        def enforce_wall_deadline():
            nonlocal deadline_signal_wall
            while not wall_watchdog_done.is_set():
                remaining = deadline - time.time()
                if remaining > 0:
                    wall_watchdog_done.wait(min(remaining, 0.1))
                    continue
                # Send the stop independently of telemetry and give the agent no extra shutdown time to write.
                try:
                    os.killpg(pgid, signal.SIGKILL)
                except ProcessLookupError:
                    pass  # The group has already exited. There can still be detached children.
                else:
                    deadline_signal_wall = time.time()
                for pid, birth in observed_processes:
                    usage = proc_rusage(pid)
                    if usage is not None and usage[2] == birth:
                        kill_pids((pid,))
                return

        wall_watchdog = threading.Thread(
            target=enforce_wall_deadline, daemon=True, name="agent-deadline"
        )
        wall_watchdog.start()
        cpu_tick, scan_tick, gpu_tick, tok_tick, status_tick = (
            Sampler(cpu_sample_s),
            Sampler(scan_s),
            Sampler(gpu_sample_s),
            Sampler(0.5),
            Sampler(1.0),
        )
        tok_summary = None
        saw_live_token_usage = False
        saw_live_token_cost = False
        last_server_check = time.time()

        def agent_exited() -> bool:
            # Detect exit without reaping, so the final sample still reads the agent's own CPU.
            return proc.returncode is not None or proc_exited(proc.pid)

        def write_status():
            token_mode = tok_summary.get("mode") if tok_summary else "pending"
            st = {
                "cpu_cap_s": cpu_cap_s,
                "cpu_used_s": round(ledger.total, 2),
                "token_cap_usd": token_cap_usd,
                "token_stop_usd": (
                    round(max(0.0, token_cap_usd - live_tokens.max_request_cost), 4)
                    if token_cap_usd is not None
                    else None
                ),
                "token_usage_live": saw_live_token_usage,
                "token_mode": token_mode,
                "cost_usd": (tok_summary or {}).get("cost_usd_list"),
                "tokens": tok_summary,
                "gpu_s": round(gpu.seconds(), 2),
                "gpu_cap_s": gpu_cap_s,
                "updated": time.time(),
            }
            tmp = status_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(st) + "\n")
            os.replace(tmp, status_path)

        while deadline_signal_wall is None and not agent_exited():
            if cpu_tick.due():
                ledger.sample(scan=scan_tick.due())
                observed_processes = tuple(ledger.nodes)
                if caps is not None:
                    caps.set_members(ledger.nodes.values())
                if cpu_cap_s is not None and ledger.total >= cpu_cap_s:
                    kill_reason = "budget_cpu"
            if gpu_tick.due():
                gpu.sample(set(ledger.live_pids()))
                if gpu_cap_s is not None and gpu.seconds() >= gpu_cap_s:
                    kill_reason = kill_reason or "budget_gpu"
            if tok_tick.due():
                live_tokens.poll()
                if args.tool == "pi" and args.fake_cmd is None:
                    # pi reports "<provider>/<model id>": for MLX runs that is "mlx/default_model"
                    # (the alias pinned in models.json), not the "mlx/<catalog id>" run spec.
                    want = (
                        f"mlx/{MLX_SERVED_ID}"
                        if mlx_model_id is not None
                        else args.model.partition("#")[0]
                    )
                    other = sorted(m for m in live_tokens.pi_models if m != want)
                    if other:
                        kill_reason = kill_reason or "model_mismatch"
                        if not pi_is_local:
                            pi_stop(
                                f"{workspace}: model mismatch {other} (wanted {want})"
                            )
                    if live_tokens.pi_charges:
                        kill_reason = kill_reason or "paid_charge"
                        if not pi_is_local:
                            pi_stop(
                                f"{workspace}: provider charged {sum(live_tokens.pi_charges.values())} USD"
                            )
                    if not pi_is_local and PI_STOP.exists():
                        kill_reason = kill_reason or "pi_stopped"
                tok_summary = live_tokens.summary()
                if tok_summary and tok_summary.get("is_live"):
                    saw_live_token_usage = True
                    if tok_summary.get("cost_usd_list") is not None:
                        saw_live_token_cost = True
                        # Stop one response early: usage arrives after a response (and parallel subagents can have several
                        # in flight), so stop at the cap minus the largest single response seen so far in this run.
                        if (
                            token_cap_usd is not None
                            and tok_summary["cost_usd_list"]
                            >= token_cap_usd - live_tokens.max_request_cost
                        ):
                            kill_reason = kill_reason or "budget_tokens"
            if deadline_signal_wall is not None:
                break
            if status_tick.due():
                write_status()
            if kill_reason:
                if caps is not None:
                    caps.stop()  # resume paused processes so they can take the stop signal
                kill_process_group(pgid)
                kill_pids(
                    ledger.live_pids()
                )  # other process groups and detached processes
                break
            if time.time() - last_server_check >= 2.0:
                last_server_check = time.time()
                if server_proc.poll() is not None or (
                    not sock_path.exists() and time.time() - server_started_at > 60.0
                ):
                    # Restart a dead eval server so the agent's local evaluation keeps working.
                    server_log_f.write(
                        f"\n[run_dev] eval server gone (rc={server_proc.poll()}), restarting at {datetime.now().isoformat()}\n".encode()
                    )
                    server_log_f.flush()
                    if server_proc.poll() is None:
                        server_proc.kill()
                        server_proc.wait()
                    server_restarts += 1
                    server_proc = start_server()
                    server_started_at = time.time()
            time.sleep(0.02)

        wall_watchdog_done.set()
        wall_watchdog.join()
        if caps is not None:
            caps.stop()
        if deadline_signal_wall is not None:
            kill_reason = kill_reason or "timeout"
        exit_observed_wall = time.time() if agent_exited() else None

        if not kill_reason:
            ledger.sample(
                scan=True
            )  # the agent is a zombie here: its own CPU is still readable
            gpu.sample(set(ledger.live_pids()))
        root_ru = proc_rusage(proc.pid)
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            kill_process_group(pgid)
            proc.wait()

        end_wall = time.time()
        end_iso = datetime.now(UTC).astimezone().isoformat()
        duration_s = end_wall - start_wall
        exit_code = proc.returncode

        # Anything the agent left running (other process groups, detached) is ours to stop.
        ledger.sample(scan=True)
        gpu.sample(set(ledger.live_pids()))
        leftovers = [
            n for n in ledger.nodes.values() if n.role not in {"server", "model_server"}
        ]
        kill_pids([n.pid for n in leftovers])

        full_log_bytes = log_path.read_bytes() if log_path.is_file() else b""
        full_log_text = full_log_bytes.decode("utf-8", errors="replace")
        log_text = full_log_bytes[log_start_offset:].decode("utf-8", errors="replace")
        vibe_err = vibe_error_text(workspace) if args.tool == "vibe" else ""

        bot_path = workspace / "bot.py"
        bot_unchanged = True
        if bot_path.is_file():
            bot_unchanged = bot_path.read_bytes() == starter_bytes
        if args.wasm:
            bot_unchanged = wasm_target.is_starter(workspace, args.game)

        status = "ok"
        if kill_reason:
            status = kill_reason
            if (
                kill_reason == "timeout"
                and bot_unchanged
                and args.tool in ("opencode", "pi", "vibe", "muse")
                and any(
                    k in (final_error_text(args.tool, log_text) or "").lower()
                    for k in QUOTA_MARKERS
                )
            ):
                # The whole run went to provider rate limits (free models' shared upstream pools): no build.
                status = "quota"
        elif args.tool == "agy" and (
            exit_code == 3
            or "RESOURCE_EXHAUSTED" in log_text
            or "UNAUTHENTICATED" in log_text
        ):
            if "RESOURCE_EXHAUSTED" in log_text:
                status = "quota"
            elif "UNAUTHENTICATED" in log_text:
                status = "auth"
            elif bot_unchanged and (
                "high traffic" in log_text.lower()
                or "try again in a minute" in log_text.lower()
            ):
                # 23 Nov 2026: provider overload ("Our servers are experiencing high traffic right now, please try
                # again in a minute"), agy exit 3 after ~2.5 min: no build; retry later (run_matrix moves it aside).
                status = "quota"
            elif duration_s < 120.0 and bot_unchanged:
                status = "infra_fail"
        elif args.tool == "vibe":
            # ACP errors are structured JSONL; classify auth / quota / rate-limit endings as quota, as for other tools.
            low = vibe_err.lower()
            if any(k in low for k in QUOTA_MARKERS) or any(
                k in low
                for k in (
                    "unauth",
                    "unauthor",
                    "auth_required",
                    "forbidden",
                    "not signed in",
                )
            ):
                status = "quota"
            elif duration_s < 120.0 and bot_unchanged:
                status = "infra_fail"
        elif args.tool == "claude" and (
            '"terminal_reason":"api_error"' in log_text
            or "hit your 5-hour limit" in log_text.lower()
            or "hit your weekly limit" in log_text.lower()
        ):
            # Plan limit hit mid-run: the bot may have changed, but the run was cut short.
            status = "quota"
        elif args.tool in ("opencode", "pi", "muse") and any(
            k in (final_error_text(args.tool, log_text) or "").lower()
            for k in QUOTA_MARKERS
        ):
            # The run ended on a provider limit (free-model daily or per-minute limits): cut short, not a build.
            status = "quota"
        elif (
            args.tool == "codex"
            and '"type":"turn.failed"' in log_text
            and ("usage limit" in log_text.lower() or "rate limit" in log_text.lower())
        ):
            # ChatGPT plan limit hit mid-run (codex exits 1 after writing turn.failed).
            status = "quota"
        elif (
            args.tool in ("codex", "claude")
            and bot_unchanged
            and any(
                err in log_text.lower()
                for err in [
                    "rate limit",
                    "rate_limit",
                    "rate-limit",
                    "quota",
                    "resource_exhausted",
                    "429",
                    "insufficient_quota",
                    "usage limit",
                    "usage_limit",
                ]
            )
        ):
            status = "quota"
        elif (
            args.tool in ("opencode", "pi", "muse")
            and bot_unchanged
            and any(
                k in ln.lower()
                for ln in log_text.splitlines()
                if not ln.lstrip().startswith("{")
                for k in QUOTA_MARKERS
            )
        ):
            # Plain-text error lines (stderr) only: the JSON events carry numbers that contain "429".
            status = "quota"
        elif duration_s < 120.0 and bot_unchanged:
            status = "infra_fail"
        # 23 Nov 2026: an agy run in which the model never made one tool call and the starter bot is untouched is not
        # a build (provider overload or a login error whose text never reached dev.log): retry later.
        if (
            status == "ok"
            and args.tool == "agy"
            and bot_unchanged
            and '"step_type":"tool"' not in log_text
        ):
            status = "quota"

        # Stop the eval server and owned model sidecar now, so their CPU is in RUSAGE_CHILDREN too. The sidecar
        # delta is recorded separately; no other runner child is reaped between these two snapshots.
        try:
            server_proc.terminate()
            server_proc.wait(timeout=5.0)
        except Exception:
            server_proc.kill()
            server_proc.wait()
        if litert_proc is not None:
            litert_models_end = litert_server_models(litert_base_url, timeout=60.0)
        if mlx_proc is not None:
            mlx_models_end = mlx_server_models(mlx_base_url, timeout=60.0)
        ru_before_local = resource.getrusage(resource.RUSAGE_CHILDREN)
        stop_owned_process(litert_proc)
        stop_owned_process(mlx_proc)
        ru1 = resource.getrusage(resource.RUSAGE_CHILDREN)
        if litert_proc is not None:
            litert_cpu_exact = (ru1.ru_utime - ru_before_local.ru_utime) + (
                ru1.ru_stime - ru_before_local.ru_stime
            )
        if mlx_proc is not None:
            mlx_cpu_exact = (ru1.ru_utime - ru_before_local.ru_utime) + (
                ru1.ru_stime - ru_before_local.ru_stime
            )
        reaped_s = (ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime)
        cli_own = (
            ledger.cli_reaped
            + sum(n.own for n in ledger.nodes.values() if n.cli)
            + ledger.cli_own
        )
        if root_ru is not None and not any(
            n.cli and n.pid == proc.pid for n in ledger.nodes.values()
        ):
            cli_own = max(cli_own, ledger.cli_reaped + root_ru[0])
        escaped_s = ledger.banked_escaped + sum(
            n.own + n.child for n in ledger.nodes.values() if n.escaped
        )
        exact_s = (
            reaped_s - gpu.helper_cpu - ledger.server_baseline - cli_own + escaped_s
        )
        live_tokens.stop()
        live_tokens.poll()
        tok_final = live_tokens.summary()
        if tok_final is None:
            tok_final = parse_tokens(args.tool, full_log_text)
            if tok_final is not None:
                list_cost = list_cost_from_tokens(
                    args.tool, args.model, tok_final, prices
                )
                tok_final["cost_usd_list"] = (
                    round(list_cost, 6) if list_cost is not None else None
                )
                tok_final["price_key"] = live_tokens.price_key
        cost = (tok_final or {}).get("cost_usd_list")
        meter_path = workspace / "meter.jsonl"
        metered_s = (
            metered_cpu_seconds(meter_path.read_text(errors="replace"))
            if meter_path.is_file()
            else 0.0
        )
        cpu_summary = ledger.summary()
        cpu_summary.update(
            {
                "exact_cpu_s": round(exact_s, 2),
                "exact_method": "runner RUSAGE_CHILDREN - ioreg helpers - eval-server start-up - agent CLI own CPU "
                "+ detached processes (sampled)",
                "runner_reaped_cpu_s": round(reaped_s, 2),
                "helper_cpu_s": round(gpu.helper_cpu, 2),
                "leftover_processes_killed": len(leftovers),
            }
        )
        cpu_s = max(exact_s, ledger.total)
        cum_cpu_s = prior_cpu_s + cpu_s
        cum_gpu_s = prior_gpu_s + gpu.seconds()
        token_mode = (
            tok_final.get("mode", "unsupported") if tok_final else "unsupported"
        )
        token_source = tok_final.get("source") if tok_final else None
        wall_used_s = max(
            0.0, (exit_observed_wall or deadline_signal_wall or end_wall) - start_wall
        )
        cum_wall_s = prior_wall_s + wall_used_s
        wall_cap_s = total_wall_budget_s + grace_s
        resource_summary = caps.summary() if caps is not None else None
        mem_kills = len((resource_summary or {}).get("mem_kills") or [])
        peak_mem_gb = (resource_summary or {}).get("peak_mem_gb")
        budget_used = {
            "tokens": tok_final,
            "token_mode": token_mode,
            "token_is_live": saw_live_token_usage,
            "token_source": token_source,
            "cost_usd_list": cost,
            "over_token_cap": bool(
                token_cap_usd is not None and cost is not None and cost > token_cap_usd
            ),
            "token_cap_enforced_live": token_cap_usd is not None
            and saw_live_token_cost,
            "token_stop_rule": (
                None
                if token_cap_usd is None
                else "cap (Vibe reports cumulative usage, no per-response delta; 30 Nov 2026)"
                if args.tool == "vibe"
                else "cap minus largest single response seen (20 Nov 2026)"
            ),
            "largest_response_cost_usd": round(live_tokens.max_request_cost, 6),
            "wall_s": round(cum_wall_s, 3),
            "wall_cap_s": round(wall_cap_s, 3),
            "wall_enforced_live": True,
            "over_wall_cap": cum_wall_s > wall_cap_s + 0.25,
            "cpu_s": round(cum_cpu_s, 2),
            "over_cpu_cap": (cum_cpu_s > cpu_cap_s) if cpu_cap_s is not None else False,
            "cpu": cpu_summary,
            "gpu_s": round(cum_gpu_s, 2),
            "gpu_cap_s": gpu_cap_s,
            "over_gpu_cap": gpu_cap_s is not None and cum_gpu_s > gpu_cap_s,
            "gpu": gpu.summary(),
            "max_cores": max_cores,
            "resource_caps_enforced_live": caps is not None,
            "peak_cores_2s": (resource_summary or {}).get("peak_cores_2s"),
            "mem_cap_gb": mem_cap_gb,
            "peak_mem_gb": peak_mem_gb,
            "mem_kills": mem_kills,
            "over_mem_cap": bool(
                mem_cap_gb is not None
                and (
                    mem_kills
                    or (
                        isinstance(peak_mem_gb, (int, float))
                        and peak_mem_gb > mem_cap_gb
                    )
                )
            ),
            "metered_cpu_s": round(metered_s, 2),
            "note": (
                "resource-only hard caps: wall deadline, live CPU (process ledger), configured core/memory/GPU "
                "caps; token use and list-price cost are evidence only. cpu_s = max(exact end-of-run rusage figure, "
                "live ledger): processes killed with their parent are never reaped by the runner's tree, so after "
                "a kill the live figure is the complete one. An owned local sidecar (LiteRT-LM or MLX) is included "
                "in CPU, memory, core and sampled Metal GPU accounting; Apple Neural Engine time is not exposed by "
                "the GPU metric"
                if resource_only
                else "historical token mode: live CPU and the explicitly requested list-price token cap; "
                "cpu_s = max(exact end-of-run rusage figure, live ledger)"
            ),
        }

        pi_guard = None
        local_guard = None
        if args.tool == "pi" and args.fake_cmd is None:
            if mlx_model_id is not None:
                # Local MLX route: no OpenRouter account to check; keep the model, zero-charge and resource evidence.
                local_guard = {
                    **(mlx_guard or {}),
                    "mlx_model": mlx_model_id,
                    "mlx_adapter_path": mlx_adapter_path,
                    "models_available_end": mlx_models_end,
                    "cpu_s_exact": (
                        round(mlx_cpu_exact, 3) if mlx_cpu_exact is not None else None
                    ),
                    "gpu_s_sampled": round(
                        sum(
                            seconds
                            for (pid, _), (_, seconds) in gpu.best.items()
                            if mlx_proc is not None and pid == mlx_proc.pid
                        ),
                        3,
                    ),
                    "models_seen": sorted(live_tokens.pi_models),
                    "provider_charged_usd": round(
                        sum(live_tokens.pi_charges.values()), 6
                    ),
                }
            elif pi_local_id is not None:
                # Local route: no OpenRouter account to check; keep the model, zero-charge and resource evidence.
                local_guard = {
                    **(litert_guard or {}),
                    "models_available_end": litert_models_end,
                    "cpu_s_exact": (
                        round(litert_cpu_exact, 3)
                        if litert_cpu_exact is not None
                        else None
                    ),
                    "gpu_s_sampled": round(
                        sum(
                            seconds
                            for (pid, _), (_, seconds) in gpu.best.items()
                            if pid == litert_proc.pid
                        ),
                        3,
                    ),
                    "models_seen": sorted(live_tokens.pi_models),
                    "provider_charged_usd": round(
                        sum(live_tokens.pi_charges.values()), 6
                    ),
                }
            else:
                time.sleep(5.0)  # let OpenRouter's accounting catch up
                after, base = openrouter_account_usage(), pi_baseline()
                pi_guard = {
                    "account_usage_before": pi_usage_before,
                    "account_usage_after": after,
                    "account_usage_baseline": base,
                    "models_seen": sorted(live_tokens.pi_models),
                    "provider_charged_usd": round(
                        sum(live_tokens.pi_charges.values()), 6
                    ),
                }
                if after is None or base is None or after > base:
                    pi_stop(
                        f"{workspace}: account usage after run {after} vs baseline {base}"
                    )
                    pi_guard["stopped_all_pi_runs"] = True

        remaining_after_s = max(0.0, total_wall_budget_s - cum_wall_s)
        resumable_after = (
            status in ("quota", "auth", "infra_fail") and remaining_after_s >= 60.0
        )
        keep_tool_home = resumable_after
        sessions = prior_sessions + [
            {
                "session": len(prior_sessions) + 1,
                "start": start_iso,
                "end": end_iso,
                "wall_s": round(wall_used_s, 3),
                "cpu_s": round(cpu_s, 2),
                "gpu_s": round(gpu.seconds(), 2),
                "exit_code": exit_code,
                "status": status,
                "isolation": isolation_desc,
            }
        ]
        saved_home_name = (
            tool_home.name
            if tool_home is not None
            else (codex_home.name if codex_home is not None else None)
        )
        resume_meta = {
            "resumable": resumable_after,
            "tool": args.tool,
            "conversation_id": extract_session_id(args.tool, full_log_text)
            or resume_session_id,
            "tool_home": saved_home_name if keep_tool_home else None,
            "elapsed_wall_s": round(cum_wall_s, 3),
            "remaining_wall_s": round(remaining_after_s, 3),
            "prior_cpu_s": round(cum_cpu_s, 2),
            "prior_gpu_s": round(cum_gpu_s, 2),
            "sessions_completed": len(sessions),
        }

        run_record = {
            "tool": args.tool,
            "model": args.model,
            "game": args.game,
            "condition": OPEN_METHOD_CONDITION,
            "attempt": att_num,
            # Unsafe if any session was unsafe.
            "sandboxed": sandboxed
            and prior_data.get("sandboxed") is not False
            and not any(r.get("backend") == "none" for r in prior_isolation),
            "isolation": isolation_desc
            if isolation_desc.get("unsafe")
            else next(
                (r for r in reversed(prior_isolation) if r.get("unsafe")),
                isolation_desc,
            ),
            "gpu_allowed": allow_gpu,
            "start": prior_sessions[0].get("start") if prior_sessions else start_iso,
            "end": end_iso,
            "duration_s": round(cum_wall_s, 2),
            "sessions": sessions,
            "resume": resume_meta,
            "wall_timing": {
                "grace_seconds": grace_s,
                "deadline_signal_elapsed_s": (
                    round(deadline_signal_wall - start_wall, 3)
                    if deadline_signal_wall is not None
                    else None
                ),
                "exit_observed_elapsed_s": round(
                    (exit_observed_wall or end_wall) - start_wall, 3
                ),
                "record_elapsed_s": round(time.time() - start_wall, 3),
            },
            "budget": {
                "wall_seconds": total_wall_budget_s,
                "wall_grace_seconds": grace_s,
                "cpu_core_seconds": cpu_cap_s,
                "gpu_core_seconds": gpu_cap_s,
                "max_cores": max_cores,
                "mem_cap_gb": mem_cap_gb,
                "meter_cpu_core_seconds": cpu_budget_s,
                # Recorded regime name, unchanged: dashboard/pipeline and experiments/reliability key on this value.
                "resource_accounting": "v7.3" if resource_only else None,
                "token_cap_usd": token_cap_usd,
                "token_cap_input_equiv": token_cap_equiv,
                "token_cap_basis": token_cap_basis,
                "price_key": live_tokens.price_key,
            },
            "exit_code": exit_code,
            "status": status,
            "eval_server_restarts": server_restarts,
            "development_feedback": "workspace_matches",
            "provider_retries": provider_retry_count(args.tool, log_text),
            "openrouter_guard": pi_guard,
            **({"local_model_guard": local_guard} if local_guard else {}),
            **(
                {
                    "mlx_model": mlx_model_id,
                    **(
                        {"mlx_adapter_path": mlx_adapter_path}
                        if mlx_adapter_path
                        else {}
                    ),
                }
                if mlx_model_id is not None
                else {}
            ),
            # Recorded contract name, unchanged: the run record's schema version, read by the analyses.
            "contract": "v6.1",
            "deliverable": "wasm" if args.wasm else "python",
            **harness,
            **(
                {"history_isolated": tool_home is not None}
                if args.tool == "agy"
                else {}
            ),
            **(
                {
                    "history_isolated": tool_home is not None,
                    "vibe_acp": {
                        "transcript": "acp.jsonl",
                        "usage_file": ".vibe_usage.json",
                        "error": vibe_err or None,
                    },
                }
                if args.tool == "vibe"
                else {}
            ),
            **(
                {"game_contract": "v6.3", "native_code": native_code}
                if game_info.get("native_code")
                else {}
            ),
            **(
                {
                    "resource_caps": {
                        "max_cores": max_cores,
                        "mem_cap_gb": mem_cap_gb,
                        "source": caps_source,
                    },
                    "resource_enforcement": resource_summary,
                }
                if (max_cores or mem_cap_gb)
                else {}
            ),
            "budget_used": budget_used,
        }

        (workspace / "run.json").write_text(json.dumps(run_record, indent=2) + "\n")
        tok_summary = tok_final
        write_status()
        # Resource-only runs report list-price cost as evidence, and a model with no config [prices.*] row has
        # none: say so rather than printing None (a missing price row is not an error in resource-only mode).
        if cost is not None:
            cost_text = f"${cost:.4f}"
        elif live_tokens.price_key is None:
            cost_text = "n/a (no [prices] row)"
        else:
            cost_text = "n/a"
        print(
            f"[{agent}] {args.game} {att_key}: status={status}, exit={exit_code}, duration={duration_s:.1f}s, "
            f"cpu={cpu_s:.1f}s (exact {exact_s:.1f}, live {ledger.total:.1f}), cost={cost_text}, "
            f"gpu={gpu.seconds():.1f}s"
        )

        return 0
    finally:
        wall_watchdog_done.set()
        if wall_watchdog is not None:
            wall_watchdog.join()
        if caps is not None:
            caps.stop()
        if proc is not None and proc.poll() is None:
            kill_process_group(proc.pid)
        if server_proc is not None:
            try:
                server_proc.terminate()
                server_proc.wait(timeout=2.0)
            except Exception:
                try:
                    server_proc.kill()
                    server_proc.wait(timeout=1.0)
                except Exception:
                    pass
        stop_owned_process(litert_proc)
        if litert_log_f is not None:
            litert_log_f.close()
        stop_owned_process(mlx_proc)
        if mlx_log_f is not None:
            mlx_log_f.close()
        server_log_f.close()
        if not (workspace / "run.json").is_file() and (workspace / "dev.log").is_file():
            # Interrupted mid-run (SIGTERM/SIGHUP/crash) before run.json was written:
            # preserve the private tool home so --resume can continue the session in-place.
            keep_tool_home = True
        if codex_home is not None:
            return_codex_login(codex_home)
            if not keep_tool_home and codex_home.exists():
                shutil.rmtree(codex_home, ignore_errors=True)
        if tool_home is not None:
            if args.tool == "pi" and not pi_is_local:
                return_login(
                    tool_home / "auth.json", Path.home() / ".pi" / "agent" / "auth.json"
                )
            elif args.tool == "opencode":
                return_login(
                    tool_home / "data" / "opencode" / "auth.json",
                    Path.home() / ".local" / "share" / "opencode" / "auth.json",
                )
            if not keep_tool_home:
                shutil.rmtree(tool_home, ignore_errors=True)
        if muse_tmp is not None and muse_tmp.exists():
            shutil.rmtree(muse_tmp, ignore_errors=True)
        if sock_path.exists():
            try:
                sock_path.unlink()
            except OSError:
                pass


if __name__ == "__main__":
    sys.exit(main())
