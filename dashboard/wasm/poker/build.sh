#!/bin/sh
# Build src/lib/games/poker/poker_engine.wasm. Needs the wasm32-unknown-unknown target.
set -eu
cd "$(dirname "$0")"
./build-crate.sh . poker_web ../../src/lib/games/poker/poker_engine.wasm
