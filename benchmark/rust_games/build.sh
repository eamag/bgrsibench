#!/bin/sh
# Rebuild benchpy (every registered Rust game) into .venv. Run after changing any crate under rust_games/.
# Release build; keep it to ~6 cores so other build queues are not starved.
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
PROJECT=${BENCH_PROJECT_ROOT:-$ROOT} # holds .venv (harness/__init__.py)
cd "$ROOT/rust_games/benchpy"
VIRTUAL_ENV="$PROJECT/.venv" CARGO_BUILD_JOBS=${CARGO_BUILD_JOBS:-6} "$PROJECT/.venv/bin/maturin" develop --release --uv
# macOS linker work-around (see tools/fix_macho_strtab.py): re-align the string table if needed.
[ "$(uname -s)" != Darwin ] || "$PROJECT/.venv/bin/python" "$ROOT/rust_games/tools/fix_macho_strtab.py" "$PROJECT"/.venv/lib/python3.12/site-packages/benchpy/benchpy*.so
"$PROJECT/.venv/bin/python" -c "import benchpy; print('benchpy games:', sorted(benchpy.GAMES))"
# The rules-only reference copy agents may read (rust_games/ itself is not readable from the sandbox).
"$PROJECT/.venv/bin/python" "$ROOT/rust_games/tools/sync_reference.py"
# The Rust referee (contract v6.3) embeds the same game crates: rebuild it with benchpy so the two never drift (its
# hosts refuse to play when they disagree).
"$ROOT/rust_games/referee/build.sh"
