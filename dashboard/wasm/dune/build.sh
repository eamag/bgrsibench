#!/bin/sh
# Build src/lib/games/dune/dune_engine.wasm. Needs the wasm32-unknown-unknown target.
# Path remapping keeps local directories out of the published binary.
set -eu
cd "$(dirname "$0")"
repo=$(cd ../../.. && pwd)
# Under node_modules so that git and prettier ignore the build output.
target=$repo/dashboard/node_modules/.cache/dune_web
# rustc applies the last matching prefix, so the home directory goes first.
RUSTFLAGS="--remap-path-prefix=$HOME=/home --remap-path-prefix=${CARGO_HOME:-$HOME/.cargo}=/cargo --remap-path-prefix=$repo=/repo" \
  cargo build --release --target wasm32-unknown-unknown --target-dir "$target"
cp "$target/wasm32-unknown-unknown/release/dune_web.wasm" ../../src/lib/games/dune/dune_engine.wasm
