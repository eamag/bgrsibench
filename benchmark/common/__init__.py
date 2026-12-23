"""Shared macOS Seatbelt sandbox, GPU/Metal controls, and CPU/memory/GPU resource caps."""

from common.resources import (
    DEFAULT_POLICY,
    GpuLog,
    ProcLedger,
    ResourceCaps,
    Sampler,
    SandboxedResult,
    TreeCPU,
    apply_resource_env,
    kill_pids,
    resolve_caps,
    run_sandboxed,
)
from common.sandbox import (
    DEFAULT_REPO_ROOT,
    GPU_DENY_RULES,
    build_bot_profile,
    build_isolated_bot_profile,
    build_sandbox_profile,
    extract_denied_reads,
    is_sandbox_available,
    rust_toolchain_paths,
    wrap_bot_command,
    wrap_isolated_bot_command,
    wrap_sandboxed_command,
)
from harness import add_local_modules

__all__ = [
    "DEFAULT_POLICY",
    "DEFAULT_REPO_ROOT",
    "GPU_DENY_RULES",
    "GpuLog",
    "ProcLedger",
    "ResourceCaps",
    "Sampler",
    "SandboxedResult",
    "TreeCPU",
    "apply_resource_env",
    "build_bot_profile",
    "build_isolated_bot_profile",
    "build_sandbox_profile",
    "extract_denied_reads",
    "is_sandbox_available",
    "kill_pids",
    "resolve_caps",
    "run_sandboxed",
    "rust_toolchain_paths",
    "wrap_bot_command",
    "wrap_isolated_bot_command",
    "wrap_sandboxed_command",
]

add_local_modules(__name__, __path__)
