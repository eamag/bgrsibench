#!/bin/sh
# Rebuilds src/lib/games/harmonies/referee/harmonies_referee.wasm. Run again when the Harmonies rules change.
set -eu
here=$(cd "$(dirname "$0")" && pwd -P)
root=$(cd "$here/../../.." && pwd -P)
target=${CARGO_TARGET_DIR:-$root/benchmark/rust_games/target/harmonies-referee}
# No builder's paths in the published module.
RUSTFLAGS="--remap-path-prefix=$HOME=/build --remap-path-prefix=$root=/repo" \
    cargo build --release --locked --target wasm32-unknown-unknown \
    --manifest-path "$here/Cargo.toml" --target-dir "$target"
mkdir -p "$here/../../src/lib/games/harmonies/referee"
cp "$target/wasm32-unknown-unknown/release/harmonies_referee.wasm" \
    "$here/../../src/lib/games/harmonies/referee/"
chmod 644 "$here/../../src/lib/games/harmonies/referee/harmonies_referee.wasm"
