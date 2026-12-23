#!/bin/sh
# Build the Rust referee and install it at rust_games/referee/bin/referee (the path engine.py runs).
# Own target directory, so it never waits on (or blocks) benchpy builds in rust_games/target. Use the shared lockfile.
# The binary is installed by rename, so a running match never sees a
# half-written file. Rebuild after changing any game crate, together with benchpy (rust_games/build.sh): the bot
# hosts refuse to play when the referee and the installed benchpy disagree about a game (build check, main.rs).
set -e
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
HERE="$ROOT/rust_games/referee"
CARGO_TARGET_DIR="$HERE/target" CARGO_BUILD_JOBS=${CARGO_BUILD_JOBS:-4} \
    cargo build --locked --release -p referee --manifest-path "$ROOT/rust_games/Cargo.toml"
mkdir -p "$HERE/bin"
cp "$HERE/target/release/referee" "$HERE/bin/.referee.new"
mv -f "$HERE/bin/.referee.new" "$HERE/bin/referee"
echo "installed $HERE/bin/referee"
