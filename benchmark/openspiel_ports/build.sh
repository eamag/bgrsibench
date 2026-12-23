#!/usr/bin/env bash
set -euo pipefail

repo_dir="$(cd "$(dirname "$0")/.." && pwd)"
project_dir="${BENCH_PROJECT_ROOT:-$repo_dir}" # holds .venv and open_spiel (harness/__init__.py)
python="$project_dir/.venv/bin/python"
checkout="$project_dir/open_spiel"
build_dir="$project_dir/scratch/openspiel-ports-build"
package_dir="$("$python" -c 'import sysconfig; print(sysconfig.get_path("platlib"))')"
export OPEN_SPIEL_INSTALL_SYSTEM_DEPS=0
export OPEN_SPIEL_ENABLE_JAX=OFF OPEN_SPIEL_ENABLE_PYTORCH=OFF
export BUILD_TYPE=Release

if [[ ! -d "$checkout/open_spiel/pybind11_abseil" ]]; then
  (cd "$checkout" && bash ./install.sh)
fi
cmake -S "$checkout/open_spiel" -B "$build_dir" \
  -DPython3_EXECUTABLE="$python" \
  -DBENCH_PORTS_DIR="$repo_dir/openspiel_ports" \
  -DCMAKE_PROJECT_open_spiel_INCLUDE="$repo_dir/openspiel_ports/ports.cmake"
cmake --build "$build_dir" --target pyspiel --parallel "${1:-4}"
module="$build_dir/python/pyspiel.so"
PYTHONPATH="$(dirname "$module")" "$python" -c \
  'import pyspiel; assert pyspiel.load_game("tag_cant_stop").new_initial_state().legal_actions() == [0, 1]'
mkdir -p "$package_dir/bench_openspiel_ports"
install -m 755 "$module" "$package_dir/bench_openspiel_ports/pyspiel.so.new"
mv "$package_dir/bench_openspiel_ports/pyspiel.so.new" "$package_dir/bench_openspiel_ports/pyspiel.so"
cat > "$package_dir/bench_openspiel_ports.pth" <<'PTH'
import os, sys; os.environ.get("BENCH_OPENSPIEL_PORTS") != "0" and sys.path.insert(0, os.path.join(sitedir, "bench_openspiel_ports"))
PTH
