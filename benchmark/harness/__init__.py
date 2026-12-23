"""Match harness package.

CODE_ROOT is this benchmark folder. PROJECT_ROOT is where .venv, runs/, results/ and other local data live, and
what bot and agent sandboxes are built around. They are the same folder unless BENCH_PROJECT_ROOT names one that
encloses it, such as a private repository that includes this one as a submodule.
"""

import os
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = Path(os.environ.get("BENCH_PROJECT_ROOT") or CODE_ROOT).resolve()
if not CODE_ROOT.is_relative_to(PROJECT_ROOT):
    raise RuntimeError(f"BENCH_PROJECT_ROOT={PROJECT_ROOT} does not contain {CODE_ROOT}")


def add_local_modules(package: str, search_path: list[str]) -> None:
    """Let PROJECT_ROOT/<package>/ add modules that are not part of this repository (it cannot replace any)."""
    local = PROJECT_ROOT.joinpath(*package.split("."))
    # os.path.isdir, not Path.is_dir: inside a sandbox the folder may be unreadable, which is not an error.
    if PROJECT_ROOT != CODE_ROOT and os.path.isdir(local):
        search_path.append(str(local))


def local_baseline_paths() -> tuple[list[Path], list[Path]]:
    """(readable, listable) paths for a process that plays a held-out baseline, which a private checkout keeps in
    PROJECT_ROOT/harness/ (local_baselines.py and _heldout/)."""
    local = PROJECT_ROOT / "harness"
    return [local / "_heldout", local / "local_baselines.py"], [local]


add_local_modules(__name__, __path__)
