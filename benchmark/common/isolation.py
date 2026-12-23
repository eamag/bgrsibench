"""common/isolation.py: pluggable process-isolation backends, selected fail-closed.

When sandbox-exec is missing (Linux) or a sandbox is disabled, the runners used to silently
execute agents and bots unsandboxed. Every entry point now selects a backend through
select_backend(): "auto" is seatbelt (macOS sandbox-exec) when available, else the container
backend when this process already runs inside the container started by container/run.sh, else
IsolationUnavailable. The "container" backend wraps nothing: the whole run is inside one
container, which protects the host but does not isolate bots, agent and referee from each other.
The passthrough "none" backend exists only behind
an explicit unsafe opt-in (--unsafe-no-sandbox / BENCH_UNSAFE_NO_SANDBOX=1, or
BENCH_BOT_NO_SANDBOX=1 for referee/bot processes) and prints a loud warning, so results produced
without isolation are always identifiable through describe() (recorded as "isolation").
"""

from __future__ import annotations

import abc
import hashlib
import os
import platform
import shlex
import sys
from collections.abc import Mapping, Sequence
from functools import lru_cache
from pathlib import Path
from typing import ClassVar

from common import sandbox

ENV_ISOLATION = (
    "BENCH_ISOLATION"  # requested backend: auto | seatbelt | container | none
)
ENV_UNSAFE = "BENCH_UNSAFE_NO_SANDBOX"  # "1": permit the unsafe passthrough backend
ENV_BOT_NO_SANDBOX = (
    "BENCH_BOT_NO_SANDBOX"  # "1": referee/bot processes run unsandboxed (unsafe)
)

BACKEND_NAMES = ("auto", "seatbelt", "container", "none")

ENV_IN_CONTAINER = "BENCH_IN_CONTAINER"  # "1": set by container/run.sh
# created by Docker and Podman inside every container they start
CONTAINER_MARKERS = (Path("/.dockerenv"), Path("/run/.containerenv"))
BENCH_ROOT = Path(__file__).resolve().parents[1]
RUN_SH = BENCH_ROOT / "container" / "run.sh"

_UNSAFE_WARNING = (
    "BENCH UNSAFE: process isolation is OFF (backend 'none'); agents/bots run UNSANDBOXED. "
    "Results are not benchmark-valid and are recorded with isolation.unsafe=true."
)

_warned_unsafe = False


class IsolationUnavailable(RuntimeError):
    """No isolation backend can serve this host and no unsafe fallback was allowed."""


class IsolationBackend(abc.ABC):
    """One process-isolation mechanism (macOS Seatbelt, whole-run container, or unsafe passthrough)."""

    name: ClassVar[str]  # "seatbelt" | "container" | "none"

    @abc.abstractmethod
    def available(self) -> bool:
        """True when this backend can isolate processes on the current host."""

    @abc.abstractmethod
    def wrap_agent_command(
        self,
        cmd: list[str],
        *,
        workspace: Path | None,
        writable_paths: Sequence[Path] = (),
        readable_paths: Sequence[Path] = (),
        env: Mapping[str, str] | None = None,
        allow_network: bool = True,
        gpu: bool = True,
        **kwargs,
    ) -> list[str]:
        """Wrap one benchmark-agent command. Backends may accept extra kwargs (repo_root,
        listable_dirs, write_protected_paths, deny_exec_paths, deny_read_paths, ...)."""

    @abc.abstractmethod
    def wrap_bot_command(
        self,
        cmd: list[str],
        *,
        submission_dir: Path | None,
        tmp_dir: Path | None,
        readable_paths: Sequence[Path] = (),
        **kwargs,
    ) -> list[str]:
        """Wrap one bot process, confined to its submission and tmp_dir."""

    @abc.abstractmethod
    def wrap_isolated_bot_command(self, cmd: list[str], **kwargs) -> list[str]:
        """Wrap an isolated per-game bot host (out-of-process referee children)."""

    def wrap_raw_profile_command(
        self, cmd: list[str], profile: str, **kwargs
    ) -> list[str]:
        """Wrap with a pre-built backend-native profile (e.g. the Rust referee's seatbelt
        profile, which bot hosts inherit because sandbox-exec cannot nest). Backends without a
        raw-profile concept fail closed."""
        raise IsolationUnavailable(
            f"isolation backend {self.name!r} cannot wrap raw sandbox profiles"
        )

    @abc.abstractmethod
    def describe(self) -> dict:
        """Recorded as "isolation" in run.json / league metadata. Must include "backend",
        "unsafe" and "platform"."""


class SeatbeltBackend(IsolationBackend):
    """macOS sandbox-exec, delegating profile construction to common.sandbox."""

    name: ClassVar[str] = "seatbelt"

    def available(self) -> bool:
        return sandbox.is_sandbox_available()

    def wrap_agent_command(
        self,
        cmd: list[str],
        *,
        workspace: Path | None,
        writable_paths: Sequence[Path] = (),
        readable_paths: Sequence[Path] = (),
        env: Mapping[str, str] | None = None,
        allow_network: bool = True,
        gpu: bool = True,
        **kwargs,
    ) -> list[str]:
        # env / allow_network are accepted for interface parity; the seatbelt profile controls
        # filesystem and (for bots) network, and the agent profile always allows network today.
        return sandbox.wrap_sandboxed_command(
            cmd,
            workspace=workspace,
            readable_paths=readable_paths,
            writable_paths=writable_paths,
            allow_gpu=gpu,
            **kwargs,
        )

    def wrap_bot_command(
        self,
        cmd: list[str],
        *,
        submission_dir: Path | None,
        tmp_dir: Path | None,
        readable_paths: Sequence[Path] = (),
        **kwargs,
    ) -> list[str]:
        if "gpu" in kwargs:
            allow_gpu = kwargs.pop("gpu")
        else:
            allow_gpu = kwargs.pop("allow_gpu", True)
        paths = ([submission_dir] if submission_dir is not None else []) + list(
            readable_paths
        )
        return sandbox.wrap_bot_command(
            cmd,
            readable_paths=paths,
            tmp_dir=tmp_dir,
            allow_gpu=allow_gpu,
            **kwargs,
        )

    def wrap_isolated_bot_command(self, cmd: list[str], **kwargs) -> list[str]:
        return sandbox.wrap_isolated_bot_command(cmd, **kwargs)

    def wrap_raw_profile_command(
        self, cmd: list[str], profile: str, **kwargs
    ) -> list[str]:
        return ["sandbox-exec", "-p", profile] + cmd

    def describe(self) -> dict:
        return {
            "backend": self.name,
            "unsafe": False,
            "platform": platform.system().lower(),
            "sandbox_exec": sandbox.shutil.which("sandbox-exec"),
            "profile_sha256": _seatbelt_profile_sha256(),
        }


class NoneBackend(IsolationBackend):
    """No isolation: every command passes through unchanged. Always unsafe."""

    name: ClassVar[str] = "none"

    def available(self) -> bool:
        return True

    def wrap_agent_command(self, cmd: list[str], **kwargs) -> list[str]:
        return list(cmd)

    def wrap_bot_command(self, cmd: list[str], **kwargs) -> list[str]:
        return list(cmd)

    def wrap_isolated_bot_command(self, cmd: list[str], **kwargs) -> list[str]:
        return list(cmd)

    def wrap_raw_profile_command(
        self, cmd: list[str], profile: str, **kwargs
    ) -> list[str]:
        return list(cmd)

    def describe(self) -> dict:
        return {
            "backend": self.name,
            "unsafe": True,
            "platform": platform.system().lower(),
        }


def in_container() -> bool:
    """True only inside a container started by container/run.sh (its env flag and the runtime's
    marker file; either alone is not enough)."""
    return os.environ.get(ENV_IN_CONTAINER) == "1" and any(
        marker.exists() for marker in CONTAINER_MARKERS
    )


def container_command() -> str:
    """The run.sh invocation that repeats the current command inside the container."""
    args = list(getattr(sys, "orig_argv", [sys.executable, *sys.argv]))[1:]
    prefix = str(BENCH_ROOT) + os.sep
    args = [a.removeprefix(prefix) for a in args]
    return shlex.join(["sh", str(RUN_SH), "python", *args])


class ContainerBackend(IsolationBackend):
    """The whole run is already inside one container (container/run.sh), so nothing is wrapped.
    Filesystem, process and network arguments (deny_read_paths, tmp_dir, ...) have no effect:
    bots, the agent and the referee share one container and one user."""

    name: ClassVar[str] = "container"

    def available(self) -> bool:
        return in_container()

    def wrap_agent_command(self, cmd: list[str], **kwargs) -> list[str]:
        return list(cmd)

    def wrap_bot_command(self, cmd: list[str], **kwargs) -> list[str]:
        return list(cmd)

    def wrap_isolated_bot_command(self, cmd: list[str], **kwargs) -> list[str]:
        return list(cmd)

    def wrap_raw_profile_command(
        self, cmd: list[str], profile: str, **kwargs
    ) -> list[str]:
        return list(cmd)

    def describe(self) -> dict:
        return {
            "backend": self.name,
            "unsafe": False,
            "platform": platform.system().lower(),
            "scope": "whole-run",
            "bot_isolation": False,
            "runtime": os.environ.get("BENCH_CONTAINER_RUNTIME") or None,
            "image": os.environ.get("BENCH_CONTAINER_IMAGE") or None,
            "image_digest": os.environ.get("BENCH_CONTAINER_IMAGE_ID") or None,
        }


@lru_cache(maxsize=1)
def _seatbelt_profile_sha256() -> str:
    """sha256 of the common.sandbox source: identifies the profile-generation code a run used."""
    try:
        return hashlib.sha256(Path(sandbox.__file__).read_bytes()).hexdigest()
    except OSError:
        return ""


def _warn_unsafe() -> None:
    global _warned_unsafe
    if not _warned_unsafe:
        _warned_unsafe = True
        print(f"*** {_UNSAFE_WARNING} ***", file=sys.stderr, flush=True)


def unsafe_permitted(allow_unsafe: bool = False) -> bool:
    return allow_unsafe or os.environ.get(ENV_UNSAFE) == "1"


def select_backend(
    requested: str | None = None, *, allow_unsafe: bool = False
) -> IsolationBackend:
    """Resolve the isolation backend: the argument, else $BENCH_ISOLATION, else "auto".

    "auto" = seatbelt when sandbox-exec exists, else the container backend when running inside
    container/run.sh, else IsolationUnavailable (fail closed: never silently unsandboxed). The
    unsafe "none" backend needs allow_unsafe=True or BENCH_UNSAFE_NO_SANDBOX=1 and warns loudly on
    stderr; with that opt-in "auto" falls back to it only when no sandbox backend is available.
    """
    name = (requested or os.environ.get(ENV_ISOLATION) or "auto").strip().lower()
    if name not in BACKEND_NAMES:
        raise IsolationUnavailable(
            f"unknown isolation backend {name!r}; choose from {', '.join(BACKEND_NAMES)}"
        )
    if name == "none":
        if not unsafe_permitted(allow_unsafe):
            raise IsolationUnavailable(
                "isolation backend 'none' runs agents/bots WITHOUT a sandbox; pass "
                "--unsafe-no-sandbox or set BENCH_UNSAFE_NO_SANDBOX=1 to allow it"
            )
        _warn_unsafe()
        return NoneBackend()
    if name == "seatbelt":
        backend = SeatbeltBackend()
        if not backend.available():
            raise IsolationUnavailable(
                "isolation backend 'seatbelt' requested but sandbox-exec was not found "
                "(seatbelt needs macOS). Use --isolation auto."
            )
        return backend
    if name == "auto":
        seatbelt = SeatbeltBackend()
        if seatbelt.available():
            return seatbelt
    container = ContainerBackend()
    if container.available():
        return container
    if name == "auto" and unsafe_permitted(allow_unsafe):
        _warn_unsafe()
        return NoneBackend()
    raise IsolationUnavailable(
        "not running inside the benchmark container, and agents/bots are never run unsandboxed "
        "by default. Re-run inside Docker or Podman:\n\n"
        f"    {container_command()}\n\n"
        "(build the image first, see container/README.md). --unsafe-no-sandbox runs without "
        "isolation and marks the results unsafe."
    )


def bots_unsafe_requested() -> bool:
    """BENCH_BOT_NO_SANDBOX=1: the operator asked for unsandboxed referee/bot processes."""
    return os.environ.get(ENV_BOT_NO_SANDBOX) == "1"


def select_bot_backend() -> IsolationBackend:
    """Backend for referee/bot processes: BENCH_BOT_NO_SANDBOX=1 forces the unsafe passthrough
    (warned, and recorded through describe()); otherwise the standard fail-closed selection."""
    if bots_unsafe_requested():
        return select_backend("none", allow_unsafe=True)
    return select_backend()


def describe_current() -> dict:
    """describe() of the backend the referee/bot paths would use, for league/match metadata;
    never raises (records {"backend": "unavailable", "unsafe": true} instead)."""
    try:
        return select_bot_backend().describe()
    except IsolationUnavailable as exc:
        return {
            "backend": "unavailable",
            "unsafe": True,
            "platform": platform.system().lower(),
            "error": str(exc),
        }
