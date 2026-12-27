#!/bin/sh
# Usage: ./build-crate.sh <crate folder> <crate name> <output .wasm>
# Builds a crate that uses the benchmark's poker engine for wasm32-unknown-unknown.
#
# rs_poker asks for two tokio features (rt-multi-thread and fs) that do not exist on wasm32, so the build uses
# a copy of rs_poker without them and without the one module that needs them (it writes game logs to disk). getrandom, which rs_poker also links,
# has no source here and is never called: the engine deals from its own seeded generator.
# Path remapping keeps local directories out of the published binary.
set -eu
crate=$(cd "$1" && pwd)
repo=$(cd "$(dirname "$0")/../../.." && pwd)
# Under node_modules so that git and prettier ignore the build output.
target=$repo/dashboard/node_modules/.cache/$2
source=$(cargo metadata --format-version 1 --manifest-path "$repo/benchmark/rust_games/Cargo.toml" |
  grep -o '"manifest_path":"[^"]*/rs_poker-[^"]*/Cargo.toml"' | head -1 | cut -d'"' -f4)
rm -rf "$target/rs_poker"
mkdir -p "$target"
cp -R "$(dirname "$source")" "$target/rs_poker"
chmod -R u+w "$target/rs_poker"
sed -i.orig -e '/^    "rt-multi-thread",$/d' -e '/^    "fs",$/d' "$target/rs_poker/Cargo.toml"
sed -i.orig -e '/directory_historian/d' "$target/rs_poker/src/arena/historian/mod.rs"
RUSTFLAGS="${WASM_FLAGS:-} --cfg getrandom_backend=\"unsupported\" --remap-path-prefix=$HOME=/home --remap-path-prefix=${CARGO_HOME:-$HOME/.cargo}=/cargo --remap-path-prefix=$repo=/repo" \
  cargo build --release --target wasm32-unknown-unknown --target-dir "$target" \
  --manifest-path "$crate/Cargo.toml" --config "patch.crates-io.rs_poker.path=\"$target/rs_poker\""
cp "$target/wasm32-unknown-unknown/release/$2.wasm" "$3"
