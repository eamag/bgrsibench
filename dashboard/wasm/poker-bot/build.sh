#!/bin/sh
# Build static/play/bots/sonnet/poker.wasm from the bot's published files. Needs wasm32-unknown-unknown.
# Usage: ./build.sh <folder of the build: pk_src/, strategy.bin and tables.bin>
#
# The Rust engine (pk_src) is the bot's own, with one change: it reads the time from the host, because
# WebAssembly has no clock. src/bot.rs is a port of its bot.py.
set -eu
build=$(cd "$1" && pwd)
cd "$(dirname "$0")"
repo=$(cd ../../.. && pwd)
# Under node_modules so that git and prettier ignore the build output.
target=$repo/dashboard/node_modules/.cache/poker_bot_web
mkdir -p "$target/pk" ../../static/play/bots/sonnet
for name in abstraction cards eval features river runtime tree; do
  sed -e 's/crate::/crate::pk::/g' -e 's/^use std::time::Instant;/use crate::clock::Instant;/' -e 's|^//!|//|' \
    "$build/pk_src/src/$name.rs" >"$target/pk/$name.rs"
done
cp "$build/strategy.bin" "$build/tables.bin" "$target/pk/"
export POKER_BOT_PK="$target/pk"
WASM_FLAGS="-C target-feature=+simd128" \
  ../poker/build-crate.sh . poker_bot_web ../../static/play/bots/sonnet/poker.wasm
