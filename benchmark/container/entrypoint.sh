#!/bin/sh
# First process of a benchmark container, started by run.sh: run.sh covers benchmark/.venv with an
# empty tmpfs (the host's environment cannot run here), and the runner expects .venv/bin/python.
set -e
BENCH=$1
shift
python3 -m venv --system-site-packages --without-pip "$BENCH/.venv"
# rust_games/build.sh calls .venv/bin/maturin
ln -sf "$(command -v maturin)" "$BENCH/.venv/bin/maturin"
PATH="$BENCH/.venv/bin:$PATH"
export PATH
exec "$@"
