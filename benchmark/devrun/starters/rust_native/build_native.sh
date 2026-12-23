#!/bin/sh
# Build this crate's Python extension module and put it next to bot.py.
#   ./native_template/build_native.sh      builds the crate in this script's directory (copy the directory to
#                                          start your own crate: the copy's build_native.sh builds the copy)
# Offline release build: only crates already in the local cargo registry, no network. Build output goes to
# <workspace>/.native_target/, which is not part of the submission; the module is copied to <workspace>/<name>.so,
# where <name> is the [lib] name in Cargo.toml (the name you import). The CPU it uses counts toward your budget.
set -eu
PY="${PYO3_PYTHON:-python3.12}"  # the benchmark Python (the one that runs your bot)
CRATE_DIR=$(cd "$(dirname "$0")" && pwd)
WS=$CRATE_DIR  # the workspace: the nearest directory at or above the crate that holds bot.py
while [ "$WS" != "/" ] && [ ! -f "$WS/bot.py" ]; do WS=$(dirname "$WS"); done
if [ ! -f "$WS/bot.py" ]; then echo "build_native.sh: no bot.py at or above $CRATE_DIR" >&2; exit 1; fi
OUT_DIR=${NATIVE_OUT_DIR:-$WS}

command -v cargo >/dev/null 2>&1 || PATH="/opt/homebrew/opt/rustup/bin:$PATH"
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$WS/.native_target}"
export CARGO_NET_OFFLINE=true
export CARGO_BUILD_JOBS="${CARGO_BUILD_JOBS:-4}"
export PYO3_PYTHON="${PYO3_PYTHON:-$PY}"
# Name the SDK and the linker directly: the xcrun shims cannot write their cache inside the sandbox (noisy warnings).
if [ -z "${SDKROOT:-}" ]; then
  SDKROOT=$(xcrun --show-sdk-path 2>/dev/null || true)
  if [ -n "$SDKROOT" ]; then export SDKROOT; fi
fi
HOST=$(rustc -vV | sed -n 's/^host: //p')
LINKER_VAR=CARGO_TARGET_$(echo "$HOST" | tr 'a-z-' 'A-Z_')_LINKER
if [ -z "$(eval echo "\${$LINKER_VAR:-}")" ]; then
  CLANG=$(xcrun -f clang 2>/dev/null || true)
  if [ -n "$CLANG" ]; then export "$LINKER_VAR=$CLANG"; fi
fi

cargo build --release --offline --manifest-path "$CRATE_DIR/Cargo.toml"

LIB=$("$PY" -c 'import sys, tomllib
d = tomllib.load(open(sys.argv[1], "rb"))
print(str((d.get("lib") or {}).get("name") or d["package"]["name"]).replace("-", "_"))' "$CRATE_DIR/Cargo.toml")
SUFFIX=dylib
[ "$(uname -s)" = Darwin ] || SUFFIX=so
SRC="$CARGO_TARGET_DIR/release/lib$LIB.$SUFFIX"
if [ ! -f "$SRC" ]; then echo "build_native.sh: $SRC not built (is [lib] crate-type = [\"cdylib\"]?)" >&2; exit 1; fi
OUT="$OUT_DIR/$LIB.so"
TMP="$OUT_DIR/.$LIB.so.tmp.$$"
cp "$SRC" "$TMP"
# macOS linker work-around: re-align the string table if needed (dyld refuses a mis-aligned one).
[ "$SUFFIX" = so ] || "$PY" "$CRATE_DIR/fix_macho_strtab.py" "$TMP" >/dev/null
mv -f "$TMP" "$OUT"  # a new file: a process that already loaded the old module keeps its copy

cd "$OUT_DIR"
"$PY" -c "import $LIB; print('import ok: $LIB (' + ', '.join(n for n in dir($LIB) if not n.startswith('_')) + ')')"
echo "built $OUT"
echo "in bot.py:  import $LIB      (the submission directory is on sys.path when bot.py is loaded)"
echo "ship the crate's Cargo.toml, Cargo.lock and src/ with it; .native_target/ is not part of the submission"
