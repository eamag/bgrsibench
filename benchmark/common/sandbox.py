"""common/sandbox.py: macOS Seatbelt profiles and sandbox-exec wrappers with GPU/Metal controls.

This is best-effort containment for benchmark hygiene (stop agents and bots from reading the owner's files, other
runs or the opponent, and from writing outside their run). It is NOT a boundary against hostile code. Run
untrusted code in a VM or on a disposable machine.

Policy, all profiles:
- `(allow default)` base, then: every file write is denied except explicit paths, standard devices and Metal shader
  caches; every read under $HOME (and under a private research tree holding the checkout) is denied except an explicit
  allowlist (run paths, interpreter, runtimes); secrets and mounted volumes are denied last.
- LaunchServices `open`, AppleEvents, launchd job submission and the pasteboard are denied.
Agent ("dev") profile, i.e. `wrap_sandboxed_command` with a workspace: adds the Rust/uv/bun toolchains (read only),
the launched agent CLI's own install and login paths (`_agent_cli_access`), and denies Unix sockets outside the
writable paths (an SSH agent or Docker socket would be a way out). Network stays open.
Referee and bot profiles (no workspace): no network and no shared-memory writes. Bot profiles also: no signals to or
inspection of other processes, writes only in `tmp_dir` and the Metal shader caches.

Not covered: the Metal shader caches are writable and shared (a channel between runs or opponents unless
`allow_gpu=False`); reads outside $HOME (system files, other users' world-readable files), Mach/XPC services other than the
ones above, process arguments and environments visible to agents, TCP to localhost services, resource exhaustion.

SBPL precedence (checked on macOS 27.3, see test_sandbox.py): the last matching rule wins, except that a rule naming
a specific operation (`file-read-data`) beats a wildcard rule (`file-read*`) whatever the order.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path

# The checkout that holds .venv and local data (harness.PROJECT_ROOT, read here to keep this package standalone).
DEFAULT_REPO_ROOT = Path(
    os.environ.get("BENCH_PROJECT_ROOT") or Path(__file__).resolve().parents[1]
).resolve()


def get_ancestors_under_root(
    path: Path | str, repo_root: Path | str = DEFAULT_REPO_ROOT
) -> list[Path]:
    """Return all ancestor directories of `path` from `repo_root` down to `path.parent` (inclusive)."""
    p = Path(path).resolve()
    r = Path(repo_root).resolve()
    try:
        rel = p.relative_to(r)
    except ValueError:
        return []

    ancestors = [r]
    curr = r
    for part in rel.parts[:-1]:
        curr = curr / part
        ancestors.append(curr)
    return ancestors


SENSITIVE_HOME_ENTRIES = (
    ".claude",
    ".ssh",
    ".gnupg",
    ".aws",
    ".kube",
    ".docker",
    ".netrc",
    ".git-credentials",
    ".config/gcloud",
    ".config/gh",
    # Codex: personal instructions, memories and past sessions (auth.json stays readable).
    ".codex/AGENTS.md",
    ".codex/sessions",
    ".codex/archived_sessions",
    ".codex/history.jsonl",
    ".codex/session_index.jsonl",
    ".codex/memories",
    ".codex/memories_v2",
    ".codex/skills",
    ".codex/plans",
    ".codex/plugins",
    ".codex/attachments",
    ".codex/transcription-history.jsonl",
    ".codex/dictation-history",
    # opencode: past sessions and auth; each run gets a private XDG_DATA_HOME/XDG_STATE_HOME.
    ".local/share/opencode",
    ".local/state/opencode",
    # pi: sessions, login and settings; each run gets a private PI_CODING_AGENT_DIR.
    # The launcher and its releases (.pi/agent/bin, .pi/agent/install) stay readable.
    ".pi/agent/sessions",
    ".pi/agent/auth.json",
    ".pi/agent/settings.json",
    # agy (Antigravity): past conversations, brains, summary databases and MCP config;
    # each run gets a private HOME with a fresh .gemini. Login lives in Keychain.
    ".gemini",
    # Vibe: user instructions (AGENTS.md), past sessions and logs; each run gets a private VIBE_HOME.
    ".vibe",
    # Secret referee seed key directories (both current and historical locations stay hidden).
    ".config/boardgamersibench",
    ".config/bench",
    ".config/tracka",
)
HOME_DIRS_KEPT_READABLE = ("Library", "Applications")
# Inside ~/Library only these stay readable, avoiding macOS TCC prompts (Photos/Containers/etc.)
# and preventing access to browser profiles, mail, or unrelated app data.
LIBRARY_ENTRIES_KEPT_READABLE = (
    "Keychains",
    "Preferences",
    "Python",
    "Fonts",
    "Caches",
)
LIBRARY_CACHES_KEPT_READABLE = (
    "claude-cli-nodejs",
    "Codex",
    "bun",
    "Yarn",
    "pip",
    "pnpm",
    "uv",
    "com.apple.python",
)
# Outside the home directory: mounted/network volumes.
SYSTEM_DENIED_PATHS = ("/Volumes",)
# Private unrelated repos in $HOME that evaluated agents must never read.
ALWAYS_DENIED_HOME_ENTRIES = ("harmonies",)

# Seatbelt rules that disable Metal / Apple Silicon GPU device access when allow_gpu=False.
GPU_DENY_RULES = (
    '(deny iokit-open (iokit-user-client-class-regex #"^(AGX|IOGPU|IOAccelerator).*"))',
)

# Standard devices a process still needs even when global file-write* is denied.
STD_DEVICE_WRITE_RULES = (
    '(allow file-write* (literal "/dev/null"))',
    '(allow file-write* (literal "/dev/zero"))',
    '(allow file-write* (literal "/dev/random"))',
    '(allow file-write* (literal "/dev/urandom"))',
)


@lru_cache(maxsize=4)
def _darwin_user_dir(conf_name: str) -> Path | None:
    """Resolve macOS per-user temp/cache directories (`DARWIN_USER_TEMP_DIR` / `DARWIN_USER_CACHE_DIR`)."""
    try:
        val = os.confstr(f"CS_{conf_name}")
        if val:
            return Path(val).resolve()
    except (ValueError, OSError, AttributeError):
        pass
    try:
        out = subprocess.check_output(
            ["getconf", conf_name], text=True, stderr=subprocess.DEVNULL, timeout=5
        ).strip()
        if out:
            return Path(out).resolve()
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def metal_cache_dirs() -> list[Path]:
    """Per-user macOS Metal / MPSGraph shader cache subpaths needed for clean GPU compute.

    MPSGraph writes transient shader graph caches into `<DARWIN_USER_TEMP_DIR>/com.apple.MetalPerformanceShadersGraph`,
    which would otherwise be blocked by the shared temp-dir deny or a bot profile's global `file-write*` deny.
    """
    dirs: list[Path] = []
    user_tmp = _darwin_user_dir("DARWIN_USER_TEMP_DIR")
    if user_tmp is not None:
        dirs.append(user_tmp / "com.apple.MetalPerformanceShadersGraph")
    user_cache = _darwin_user_dir("DARWIN_USER_CACHE_DIR")
    if user_cache is not None:
        for name in ("com.apple.metal", "com.apple.metalfe"):
            dirs.append(user_cache / name)
    return dirs


def _metal_cache_allow_rules() -> list[str]:
    return [
        f'(allow file-read* file-write* (subpath "{p}"))' for p in metal_cache_dirs()
    ]


def library_denied_paths(home: Path) -> list[Path]:
    """Every ~/Library entry except LIBRARY_ENTRIES_KEPT_READABLE, and every ~/Library/Caches entry
    except the tool caches. Listing ~/Library itself stays allowed so nested sandboxes can build profiles."""
    library = home / "Library"
    denied: list[Path] = []
    try:
        entries = sorted(library.iterdir())
    except OSError:
        return denied
    for entry in entries:
        if entry.name == "Caches":
            try:
                caches = sorted(entry.iterdir())
            except OSError:
                caches = []
            denied += [c for c in caches if c.name not in LIBRARY_CACHES_KEPT_READABLE]
        elif entry.name not in LIBRARY_ENTRIES_KEPT_READABLE:
            denied.append(entry)
    return denied


def home_denied_paths(repo_root: Path) -> list[Path]:
    """Home-directory paths that are sensitive: known credential and transcript locations, plus every non-hidden
    top-level directory (other projects, Documents, Downloads ...) except the one containing repo_root.
    Profiles no longer rely on this sweep (all of $HOME is closed to reads); kept for callers that want the list."""
    home = Path.home().resolve()
    denied: list[Path] = [home / e for e in SENSITIVE_HOME_ENTRIES]
    denied += [home / e for e in ALWAYS_DENIED_HOME_ENTRIES]
    try:
        repo_top = home / repo_root.resolve().relative_to(home).parts[0]
    except (ValueError, IndexError):
        repo_top = None
    try:
        entries = sorted(home.iterdir())
    except OSError:
        entries = []
    for entry in entries:
        if entry.name.startswith(".") or entry.name in HOME_DIRS_KEPT_READABLE:
            continue
        if repo_top is not None and entry == repo_top:
            continue
        try:
            is_dir = entry.is_dir()
        except OSError:
            # Nested profile construction inside an already-sandboxed worker cannot stat denied dirs.
            is_dir = False
        if is_dir:
            denied.append(entry)
    for env_key in ("BENCH_SEED_KEY_FILE", "TRACKA_SEED_KEY_FILE"):
        key_override = os.environ.get(env_key)
        if key_override:
            denied.append(Path(key_override).expanduser().resolve())
    denied += library_denied_paths(home)
    denied += [Path(p) for p in SYSTEM_DENIED_PATHS]
    return denied


# Temp locations a tool must still reach (keep as small as possible).
TEMP_EXCEPTIONS: tuple[str, ...] = ()


def shared_temp_dirs(repo_root: Path | str = DEFAULT_REPO_ROOT) -> list[Path]:
    """/tmp and the per-user temp directory (/var/folders/.../T), resolved to their real paths."""
    root_str = str(Path(repo_root).resolve())
    dirs = {Path("/private/tmp")}
    user_tmp = _darwin_user_dir("DARWIN_USER_TEMP_DIR")
    for t in (user_tmp, os.environ.get("TMPDIR")):
        if t:
            rp = Path(t).resolve()
            if not str(rp).startswith(root_str):
                dirs.add(rp)
    return sorted(dirs)


def rust_toolchain_paths() -> list[Path]:
    """The shared Rust toolchain a sandboxed native build reads but must never write."""
    home = Path.home()
    paths = [
        Path(os.environ.get("CARGO_HOME") or home / ".cargo"),
        Path(os.environ.get("RUSTUP_HOME") or home / ".rustup"),
    ]
    cargo = shutil.which("cargo")
    if cargo:
        real = Path(cargo).resolve()
        if "Cellar" in real.parts and len(real.parents) > 2:
            paths.append(real.parents[1])
    out: list[Path] = []
    for p in paths:
        rp = p.resolve()
        if rp.exists() and rp not in out:
            out.append(rp)
    return out


# Ways to have some other, unsandboxed process act for the caller, plus the clipboard.
ESCAPE_DENY_RULES = (
    "(deny lsopen)",
    "(deny appleevent-send)",
    "(deny job-creation)",
    '(deny mach-lookup (global-name "com.apple.pasteboard.1"))',
)

# Devices a dev process writes besides STD_DEVICE_WRITE_RULES (terminals, pseudo-terminals, /dev/fd).
DEV_DEVICE_WRITE_RULES = (
    '(allow file-write* (regex #"^/dev/tty"))',
    '(allow file-write* (literal "/dev/ptmx"))',
    '(allow file-write* (literal "/dev/dtracehelper"))',
    '(allow file-write* (subpath "/dev/fd"))',
)

# Ways out of a referee or bot process that are not file writes: the network (Unix sockets included) and
# shared memory, which outlives the process and is visible to the opponent.
NO_CHANNEL_RULES = (
    "(deny network*)",
    "(deny ipc-posix-shm-write*)",
    "(deny ipc-sysv*)",
)

# Unix sockets outside the writable paths an agent still needs (name resolution and logging).
SYSTEM_UNIX_SOCKETS = ("/private/var/run/mDNSResponder", "/private/var/run/syslog")


def _link_chain(path: Path | str) -> list[Path]:
    """`path`, every symlink met while resolving it, and the final target (last)."""
    start = Path(path).absolute()
    seen = [start]
    cur = Path(start.anchor)
    parts = list(start.parts[1:])
    hops = 0
    while parts:
        cur = cur / parts.pop(0)
        try:
            target = os.readlink(cur)
        except OSError:
            continue
        hops += 1
        if hops > 40:
            break
        seen.append(cur)
        nxt = Path(os.path.normpath(cur.parent / target))
        parts = list(nxt.parts[1:]) + parts
        cur = Path(nxt.anchor)
    seen.append(cur)
    return list(dict.fromkeys(seen))


def _too_broad(path: Path) -> bool:
    """True for directories an automatically derived allow rule must never cover."""
    home = Path.home().resolve()
    if home.is_relative_to(path):
        return True
    return path in {
        home / name
        for name in (".local", ".local/share", ".config", ".cache", "Library")
    }


def _runtime_read_paths(repo_root: Path) -> list[Path]:
    """The interpreter(s) and runtimes every sandboxed process may read: the running Python (uv-managed included),
    the checkout's venv, node and JAVA_HOME."""
    home = Path.home()
    paths: list[Path] = [
        Path(sys.prefix),
        Path(sys.base_prefix),
        Path(sys.exec_prefix),
        Path(sys.executable),
        home / ".CFUserTextEncoding",
    ]
    venv = repo_root / ".venv"
    try:
        cfg = (venv / "pyvenv.cfg").read_text(encoding="utf-8")
    except OSError:
        cfg = ""
    for line in cfg.splitlines():
        key, _, value = line.partition("=")
        if key.strip() == "home" and value.strip():
            paths += [venv, Path(value.strip()).parent]
    node = shutil.which("node")
    if node:
        chain = _link_chain(node)
        paths += [*chain, chain[-1].parent.parent]
    if os.environ.get("JAVA_HOME"):
        paths.append(Path(os.environ["JAVA_HOME"]))
    return paths


def _toolchain_read_paths() -> list[Path]:
    """Developer toolchains an agent may read but not write."""
    home = Path.home()
    paths: list[Path] = [
        *rust_toolchain_paths(),
        home / ".local" / "share" / "uv" / "python",
        home / ".gitconfig",
        home / ".config" / "git",
    ]
    for name in (
        "cargo",
        "rustc",
        "rustup",
        "uv",
        "uvx",
        "bun",
        "git",
        "python3",
        "python",
    ):
        found = shutil.which(name)
        if found:
            chain = _link_chain(found)
            paths += chain
            if name.startswith("python"):
                paths.append(chain[-1].parent.parent)
    return paths


def _agent_cli_access(cmd: Sequence[str]) -> tuple[list[Path], list[Path], list[str]]:
    """(reads, writes, extra deny rules) that a known agent CLI needs under $HOME, chosen by the program launched.
    Runners that give a CLI a private home pass it in `writable_paths`; these are only what stays in the real HOME."""
    home = Path.home().resolve()
    if not cmd:
        return [], [], []
    program = str(cmd[0])
    tool = Path(program).name
    if "--vibe-bin" in cmd[:-1]:
        tool = "vibe"
        program = str(cmd[cmd.index("--vibe-bin") + 1])
    reads: list[Path] = []
    writes: list[Path] = []
    rules: list[str] = []
    found = shutil.which(program) or program
    if os.path.sep in found:
        reads += _link_chain(found)
    # Keychain logins are read, and refreshed tokens written, in this process. This exposes the whole (encrypted)
    # login keychain file to these three CLIs and everything they start.
    if tool in ("claude", "agy", "vibe"):
        keychains = home / "Library" / "Keychains"
        reads += [
            keychains,
            home / "Library" / "Preferences" / "com.apple.security.plist",
        ]
        writes.append(keychains)
    if tool == "codex":
        reads.append(home / ".codex" / "packages")
    elif tool == "claude":
        reads.append(home / ".local" / "share" / "claude")
        writes.append(home / "Library" / "Caches" / "claude-cli-nodejs")
    elif tool == "opencode":
        reads.append(home / ".config" / "opencode")
    elif tool == "pi":
        agent = home / ".pi" / "agent"
        reads += [
            agent / "bin",
            agent / "install",
            home / ".local" / "share" / "pi-node",
        ]
    elif tool == "vibe":
        chain = _link_chain(found)
        reads.append(chain[-1].parent.parent)
        reads.append(home / ".local" / "share" / "uv" / "python")
    elif tool == "muse":
        config = home / ".config" / "muse"
        data = home / ".local" / "share" / "muse"
        reads += [config, data]
        # The launcher and its installed binary live side by side in ~/.local/bin.
        rules.append(
            f'(allow file-read* (regex #"^{re.escape(str(home))}/\\.local/bin/\\.?muse"))'
        )
        # muse has no private home: shared by all muse runs (the runner should pass its per-run temp root instead).
        writes += [data, home / ".cache" / "bench_muse_tmp"]
        rules.append(
            f'(allow file-write* (regex #"^{re.escape(str(config))}/auth\\.json"))'
        )
        for name in ("skills", "plugins"):
            rules.append(f'(deny file-write* (subpath "{data / name}"))')
        for name in ("sessions", "tui-history.jsonl"):
            rules.append(f'(deny file-read* (subpath "{data / name}"))')
            rules.append(f'(deny file-read-data (subpath "{data / name}"))')
    return reads, writes, rules


def _secret_paths() -> list[Path]:
    """Denied last, so no allow rule above can expose them."""
    home = Path.home().resolve()
    paths = [
        home / e
        for e in (".config/boardgamersibench", ".config/bench", ".config/tracka")
        + ALWAYS_DENIED_HOME_ENTRIES
    ]
    cargo = Path(os.environ.get("CARGO_HOME") or home / ".cargo").resolve()
    paths += [
        cargo / "credentials",
        cargo / "credentials.toml",
        home / ".config/git/credentials",
    ]
    for env_key in ("BENCH_SEED_KEY_FILE", "TRACKA_SEED_KEY_FILE"):
        key_override = os.environ.get(env_key)
        if key_override:
            paths.append(Path(key_override).expanduser().resolve())
    paths += [Path(p) for p in SYSTEM_DENIED_PATHS]
    return paths


def build_sandbox_profile(
    repo_root: Path | str = DEFAULT_REPO_ROOT,
    workspace: Path | str | None = None,
    readable_paths: Sequence[Path | str] | None = None,
    writable_paths: Sequence[Path | str] | None = None,
    listable_dirs: Sequence[Path | str] | None = None,
    write_protected_paths: Sequence[Path | str] | None = None,
    deny_read_paths: Sequence[Path | str] | None = None,
    deny_exec_paths: Sequence[Path | str] | None = None,
    allow_gpu: bool = True,
    *,
    tmp_dir: Path | str | None = None,
    toolchains: bool = False,
    confine_unix_sockets: bool = False,
    allow_network: bool = False,
    extra_rules: Sequence[str] = (),
) -> str:
    """Build a macOS Seatbelt profile string (policy in the module docstring).

    Reads: `workspace`, `tmp_dir`, `readable_paths`, `writable_paths`, the Python/node/java runtimes and, with
    `toolchains=True`, the developer toolchains. Writes: `workspace`, `tmp_dir`, `writable_paths` (inside or outside
    `repo_root`), standard devices and Metal shader caches (`allow_gpu=True`). `listable_dirs` may be listed but their
    files not read. `write_protected_paths`, `deny_read_paths`, `deny_exec_paths`, secrets and the GPU deny are
    emitted last. `extra_rules` come after the allow rules and before those denies.
    """
    root = Path(repo_root).resolve()
    home = Path.home().resolve()
    reads: set[Path] = set()
    writes: set[Path] = set()

    for p in [workspace, tmp_dir, *(writable_paths or ())]:
        if p is not None:
            writes.update(_link_chain(p)[-1:])
            writes.add(Path(p).absolute())
    # Keep symlink paths readable too so interpreters/jars linked from worktrees stay executable.
    for p in [workspace, tmp_dir, *(readable_paths or ()), *(writable_paths or ())]:
        if p is not None:
            reads.update(_link_chain(p))
    derived = _runtime_read_paths(root)
    if toolchains:
        derived += _toolchain_read_paths()
    for p in derived:
        reads.update(q for q in _link_chain(p) if not _too_broad(q))

    # A checkout can sit inside a private research workspace (possibly outside $HOME): close that whole tree.
    boundary = root
    if root.is_relative_to(home) and root != home:
        boundary = home / root.relative_to(home).parts[0]
    closed = [home] if boundary.is_relative_to(home) else [home, boundary]

    # Path lookups (stat, realpath, getcwd) need metadata on each closed ancestor of an allowed path.
    ancestors: set[Path] = set()
    for p in reads | writes:
        ancestors.update(
            a for a in p.parents if any(a.is_relative_to(c) for c in closed)
        )
    lines = [
        "(version 1)",
        "(allow default)",
        "(deny file-write*)",
    ]
    lines += [f'(deny file-read* (subpath "{c}"))' for c in closed]
    lines += ESCAPE_DENY_RULES
    if not allow_network:
        lines += NO_CHANNEL_RULES

    # Shared temp directories are closed so parallel or subsequent runs cannot exchange files through /tmp.
    for p in shared_temp_dirs(root):
        lines.append(f'(deny file-read* (subpath "{p}"))')
    for p in TEMP_EXCEPTIONS:
        lines.append(f'(allow file-read* file-write* (subpath "{p}"))')
    if allow_gpu:
        lines.extend(_metal_cache_allow_rules())
    lines.extend(STD_DEVICE_WRITE_RULES)
    if toolchains:
        lines.extend(DEV_DEVICE_WRITE_RULES)

    for d in listable_dirs or ():
        lines.append(f'(allow file-read-data (literal "{Path(d).resolve()}"))')

    for anc in sorted(ancestors, key=lambda p: (len(p.parts), str(p))):
        lines.append(f'(allow file-read-metadata (literal "{anc}"))')

    lines += [f'(allow file-read* (subpath "{p}"))' for p in sorted(reads, key=str)]
    lines += [f'(allow file-write* (subpath "{p}"))' for p in sorted(writes, key=str)]

    if confine_unix_sockets:
        lines.append("(deny network-outbound (remote unix-socket))")
        sockets = [f'(literal "{p}")' for p in SYSTEM_UNIX_SOCKETS]
        sockets += [f'(subpath "{p}")' for p in sorted(writes, key=str)]
        lines += [f"(allow network-outbound (remote unix-socket {f}))" for f in sockets]

    lines.extend(extra_rules)

    # Explicit denies come last. file-read-data is named too: a specific allow (listable_dirs) beats file-read*.
    for p in _secret_paths():
        lines.append(f'(deny file-read* (subpath "{p}"))')
        lines.append(f'(deny file-read-data (subpath "{p}"))')
        lines.append(f'(deny file-write* (subpath "{p}"))')

    for p in write_protected_paths or ():
        lines.append(f'(deny file-write* (subpath "{Path(p).resolve()}"))')

    for p in deny_read_paths or ():
        resolved = Path(p).resolve()
        lines.append(f'(deny file-read* (subpath "{resolved}"))')
        lines.append(f'(deny file-read-data (subpath "{resolved}"))')
        lines.append(f'(deny file-read-metadata (literal "{resolved}"))')

    for p in deny_exec_paths or ():
        lines.append(f'(deny process-exec (literal "{p}"))')

    if not allow_gpu:
        lines.extend(GPU_DENY_RULES)

    return "\n".join(lines) + "\n"


# One bot process may not signal, inspect or list other processes (pid info,
# argv through sysctl kern.proc*/kern.procargs*), nor use the network.
BOT_ISOLATION_RULES = (
    "(deny signal)",
    "(allow signal (target self))",
    "(deny process-info*)",
    "(allow process-info* (target self))",
    '(deny sysctl-read (sysctl-name-prefix "kern.proc"))',
    *NO_CHANNEL_RULES,
)


def build_bot_profile(
    repo_root: Path | str = DEFAULT_REPO_ROOT,
    readable_paths: Sequence[Path | str] | None = None,
    listable_dirs: Sequence[Path | str] | None = None,
    deny_read_paths: Sequence[Path | str] | None = None,
    tmp_dir: Path | str | None = None,
    allow_gpu: bool = True,
) -> str:
    """Profile for a single bot process: read only `readable_paths` inside the repo (never the opponent),
    isolate signals/proc-info/network via BOT_ISOLATION_RULES, and confine all writes to `tmp_dir` when set."""
    base = build_sandbox_profile(
        repo_root=repo_root,
        readable_paths=[*(readable_paths or ()), *([tmp_dir] if tmp_dir else [])],
        writable_paths=[],
        listable_dirs=listable_dirs,
        deny_read_paths=deny_read_paths,
        allow_gpu=allow_gpu,
    )
    extra: list[str] = []
    if tmp_dir is not None:
        extra.append("(deny file-write*)")
        extra.append(f'(allow file-write* (subpath "{Path(tmp_dir).resolve()}"))')
        extra.extend(STD_DEVICE_WRITE_RULES)
        if allow_gpu:
            extra.extend(_metal_cache_allow_rules())
    extra.extend(BOT_ISOLATION_RULES)
    if not allow_gpu:
        extra.extend(GPU_DENY_RULES)
    return base + "\n".join(extra) + "\n"


def wrap_bot_command(
    cmd: list[str],
    repo_root: Path | str = DEFAULT_REPO_ROOT,
    readable_paths: Sequence[Path | str] | None = None,
    listable_dirs: Sequence[Path | str] | None = None,
    deny_read_paths: Sequence[Path | str] | None = None,
    tmp_dir: Path | str | None = None,
    allow_gpu: bool = True,
) -> list[str]:
    """Wrap one bot process's command with sandbox-exec and build_bot_profile."""
    return [
        "sandbox-exec",
        "-p",
        build_bot_profile(
            repo_root=repo_root,
            readable_paths=readable_paths,
            listable_dirs=listable_dirs,
            deny_read_paths=deny_read_paths,
            tmp_dir=tmp_dir,
            allow_gpu=allow_gpu,
        ),
    ] + cmd


def build_isolated_bot_profile(
    repo_root: Path | str,
    readable_paths: Sequence[Path | str] | None,
    listable_dirs: Sequence[Path | str] | None,
    tmp_dir: Path | str,
    denied_read_paths: Sequence[Path | str] = (),
    allow_gpu: bool = True,
) -> str:
    """Profile for an isolated per-game bot process (e.g., OpenSpiel or TAG out-of-process host).

    Readable: only its own submission plus listed interpreter/engine paths, with `denied_read_paths`
    explicitly closed (even if a parent referee could read them). Writable: only `tmp_dir`, standard
    devices, and (when `allow_gpu=True`) Metal shader cache subpaths. Network and process inspection denied.
    """
    return build_bot_profile(
        repo_root=repo_root,
        readable_paths=readable_paths,
        listable_dirs=listable_dirs,
        deny_read_paths=denied_read_paths,
        tmp_dir=tmp_dir,
        allow_gpu=allow_gpu,
    )


def wrap_isolated_bot_command(
    cmd: list[str],
    repo_root: Path | str,
    readable_paths: Sequence[Path | str] | None,
    listable_dirs: Sequence[Path | str] | None,
    tmp_dir: Path | str,
    denied_read_paths: Sequence[Path | str] = (),
    allow_gpu: bool = True,
) -> list[str]:
    """Wrap an isolated bot host command in its own per-game sandbox profile."""
    profile = build_isolated_bot_profile(
        repo_root=repo_root,
        readable_paths=readable_paths,
        listable_dirs=listable_dirs,
        tmp_dir=tmp_dir,
        denied_read_paths=denied_read_paths,
        allow_gpu=allow_gpu,
    )
    return ["sandbox-exec", "-p", profile] + cmd


def is_sandbox_available() -> bool:
    """Check if sandbox-exec is available on the system."""
    return shutil.which("sandbox-exec") is not None


def _cache_env(cache: Path) -> list[str]:
    """`env` prefix pointing package/model caches into the run, since the ones in $HOME are closed."""
    dirs = {
        "XDG_CACHE_HOME": cache,
        "PIP_CACHE_DIR": cache / "pip",
        "UV_CACHE_DIR": cache / "uv",
        "npm_config_cache": cache / "npm",
        "BUN_INSTALL_CACHE_DIR": cache / "bun",
        "MPLCONFIGDIR": cache / "matplotlib",
    }
    # A CLI's self-update cannot write to its install here.
    flags = ("MUSE_NO_AUTO_UPDATE=1",)
    return ["/usr/bin/env", *(f"{k}={v}" for k, v in dirs.items()), *flags]


def wrap_sandboxed_command(
    cmd: list[str],
    repo_root: Path | str = DEFAULT_REPO_ROOT,
    workspace: Path | str | None = None,
    readable_paths: Sequence[Path | str] | None = None,
    writable_paths: Sequence[Path | str] | None = None,
    listable_dirs: Sequence[Path | str] | None = None,
    write_protected_paths: Sequence[Path | str] | None = None,
    deny_read_paths: Sequence[Path | str] | None = None,
    deny_exec_paths: Sequence[Path | str] | None = None,
    allow_gpu: bool = True,
    *,
    tmp_dir: Path | str | None = None,
) -> list[str]:
    """Wrap command with sandbox-exec and the generated profile.

    With a `workspace` this is the agent ("dev") profile: toolchains, the launched CLI's own paths, confined Unix
    sockets, open network, and caches redirected to `<tmp_dir or workspace/.tmp>/cache`. Without one (the Python
    referee) none of those apply and the network is denied."""
    agent = workspace is not None
    reads = list(readable_paths or ())
    writes = list(writable_paths or ())
    rules: list[str] = []
    prefix: list[str] = []
    if agent:
        cli_reads, cli_writes, rules = _agent_cli_access(cmd)
        reads += cli_reads
        writes += cli_writes
        prefix = _cache_env(
            Path(tmp_dir or Path(workspace) / ".tmp").resolve() / "cache"
        )
    profile = build_sandbox_profile(
        repo_root=repo_root,
        workspace=workspace,
        readable_paths=reads,
        writable_paths=writes,
        listable_dirs=listable_dirs,
        write_protected_paths=write_protected_paths,
        deny_read_paths=deny_read_paths,
        deny_exec_paths=deny_exec_paths,
        allow_gpu=allow_gpu,
        tmp_dir=tmp_dir,
        toolchains=agent,
        confine_unix_sockets=agent,
        allow_network=agent,
        extra_rules=rules,
    )
    return ["sandbox-exec", "-p", profile, *prefix, *cmd]


def extract_denied_reads(
    log_text: str, repo_root: Path | str = DEFAULT_REPO_ROOT
) -> list[str]:
    """Extract repo paths that resulted in 'Operation not permitted' in a run log."""
    root_str = str(Path(repo_root).resolve())
    root_esc = re.escape(root_str)
    denied: set[str] = set()

    for line in log_text.splitlines():
        if "Operation not permitted" in line and root_str in line:
            matches = re.findall(rf"({root_esc}[^\s:\'\"\)\]]+)", line)
            for m in matches:
                clean = m.rstrip(".,;:'\"")
                denied.add(clean)

    return sorted(denied)
