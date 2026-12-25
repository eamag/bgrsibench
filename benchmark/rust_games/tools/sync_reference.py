#!/usr/bin/env python3
"""Refresh rust_games/reference/: the read-only copy of the Rust game sources that developer agents may read.

Copies, for every crate in CRATES (rules, the game trait, the Python bindings and the evaluation helpers; each must
be a workspace member), its *.md files, Cargo.toml and src/**/*.rs (never target/, tools/, harness crates such as
referee/, or anything outside the workspace). The held-out anchors live under harness/_heldout/ and are never
copied. Run by rust_games/build.sh.
"""

from __future__ import annotations

import shutil
import stat
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / "reference"
# What developer agents may read. harmonies_tools (23 Nov 2026): Harmonies evaluation helpers, usable from a native
# (Rust) bot by path dependency on reference/harmonies_tools (it depends on ../harmonies). lotr_duel (28 Nov 2026):
# the milestone-test game; its crate sources are readable like every other Rust game.
CRATES = [
    "benchgame",
    "harmonies",
    "harmonies_tools",
    "benchpy",
    "lotr_duel",
    "dune_native",
    "poker",
]
# Native Dune embeds these static rules files. The oracle game traces stay outside reference/.
DATA = {
    "dune_native": (
        "data/oracle_sweep/static_data.json",
        "data/oracle_sweep/starter_card_definitions.json",
    ),
}


def _make_writable(p: Path) -> None:
    for q in [p, *p.rglob("*")]:
        q.chmod(q.stat().st_mode | stat.S_IWUSR)


def main() -> None:
    if REF.exists():
        _make_writable(REF)
        shutil.rmtree(REF)
    REF.mkdir()
    members = tomllib.loads((ROOT / "Cargo.toml").read_text())["workspace"]["members"]
    missing = [c for c in CRATES if c not in members]
    if missing:
        raise SystemExit(f"sync_reference: not workspace members: {missing}")
    shutil.copy2(ROOT / "README.md", REF / "README.md")
    for m in CRATES:
        src = ROOT / m
        dst = REF / m
        files = [*src.glob("*.md"), src / "Cargo.toml", *(src / "src").rglob("*.rs")]
        files.extend(src / name for name in DATA.get(m, ()))
        for f in files:
            if f.is_file():
                out = dst / f.relative_to(src)
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, out)
    for q in sorted(REF.rglob("*"), reverse=True):
        q.chmod(q.stat().st_mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))
    REF.chmod(REF.stat().st_mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))
    n = sum(1 for q in REF.rglob("*") if q.is_file())
    print(f"reference copy: {n} files in {REF}")


if __name__ == "__main__":
    main()
