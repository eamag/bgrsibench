#!/bin/sh
# Build one community bot to WASM:  sh benchmark/arena/build_submission.sh submissions/community/<h>/<game>/<bot>
# Needs cargo with the wasm32-unknown-unknown target; no network, no Python.
# Writes <dir>/dist/<bot>.wasm and <bot>.wasm.sha256. Scratch files go to <dir>/target/arena
# and are removed on exit.
set -eu
export LC_ALL=C

fail() {
    echo "build_submission: $*" >&2
    exit 1
}

[ $# -eq 1 ] || fail "usage: build_submission.sh <submission dir>"
script_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
root=$(CDPATH='' cd -- "$script_dir/../.." && pwd -P)
sdk=$(CDPATH='' cd -- "$root/submissions/wasm_sdk" && pwd -P)
[ -d "$1" ] || fail "not a directory: $1"
[ ! -L "$1" ] || fail "the submission directory is a symlink"
dir=$(CDPATH='' cd -- "$1" && pwd -P)
name=$(basename "$dir")
case $name in
*[!a-z0-9_-]* | '' | -*) fail "bot directory name must match [a-z0-9_-]+, got '$name'" ;;
esac

# --- files ------------------------------------------------------------------------------------------------
for out in target dist; do
    [ ! -L "$dir/$out" ] || fail "$out is a symlink"
done
found=$(find "$dir" \( -path "$dir/target" -o -path "$dir/dist" \) -prune -o -type l -print)
[ -z "$found" ] || fail "symlinks are not allowed: $found"
found=$(find "$dir" \( -path "$dir/target" -o -path "$dir/dist" \) -prune -o \
    \( -name build.rs -o -name .cargo -o -name rust-toolchain -o -name rust-toolchain.toml \) -print)
[ -z "$found" ] || fail "forbidden (build scripts, cargo config and toolchain overrides): $found"
[ -f "$dir/Cargo.toml" ] || fail "Cargo.toml is missing"
[ -f "$dir/Cargo.lock" ] || fail "Cargo.lock is missing"
[ -f "$dir/src/lib.rs" ] || fail "src/lib.rs is missing"

# --- Cargo.toml: every line must be one of these. No other dependency, proc-macro, build key or patch fits. ---
dep_path=$(awk '
function bad(why) { print "build_submission: Cargo.toml line " NR ": " why > "/dev/stderr"; failed = 1 }
{ line = $0; sub(/^[ \t]+/, "", line); sub(/[ \t]+$/, "", line) }
line == "" || line ~ /^#/ { next }
line ~ /^\[/ {
    section = line
    if (line != "[package]" && line != "[lib]" && line != "[dependencies]" && line != "[profile.release]" && line != "[workspace]")
        bad("section not allowed: " line)
    if (seen[line]++) bad("duplicate section: " line)
    next
}
section == "[package]" && line ~ /^(name|version|license|description) = "[A-Za-z0-9 _.,:+()\/-]*"$/ { next }
section == "[package]" && line ~ /^edition = "(2021|2024)"$/ { next }
section == "[package]" && line == "publish = false" { next }
section == "[lib]" && line == "crate-type = [\"cdylib\"]" { cdylib++; next }
section == "[dependencies]" && line ~ /^arena-sdk = [{] path = "[A-Za-z0-9_.\/-]+" [}]$/ {
    split(line, q, "\""); dep = q[2]; deps++; next
}
section == "[profile.release]" && line ~ /^opt-level = ([0-3]|"s"|"z")$/ { next }
section == "[profile.release]" && line ~ /^lto = (true|false|"fat"|"thin")$/ { next }
section == "[profile.release]" && line ~ /^codegen-units = [0-9]+$/ { next }
section == "[profile.release]" && line ~ /^panic = "abort"$/ { next }
section == "[profile.release]" && line ~ /^(strip|debug|overflow-checks) = (true|false)$/ { next }
{ bad("not allowed: " line) }
END {
    if (deps != 1) { print "build_submission: [dependencies] must be exactly the arena-sdk path dependency" > "/dev/stderr"; failed = 1 }
    if (cdylib != 1) { print "build_submission: [lib] crate-type = [\"cdylib\"] is required" > "/dev/stderr"; failed = 1 }
    if (!seen["[workspace]"]) { print "build_submission: an empty [workspace] section is required" > "/dev/stderr"; failed = 1 }
    if (failed) exit 1
    print dep
}' "$dir/Cargo.toml") || fail "Cargo.toml rejected"
resolved=$(CDPATH='' cd -- "$dir/$dep_path" 2>/dev/null && pwd -P) || fail "arena-sdk path does not exist: $dep_path"
[ "$resolved" = "$sdk" ] || fail "arena-sdk must point at submissions/wasm_sdk, not $resolved"
[ "$(grep -c '^\[\[package\]\]' "$dir/Cargo.lock")" = 2 ] || fail "Cargo.lock must list only the bot and arena-sdk"
if grep -Eq '^(source|checksum) *=' "$dir/Cargo.lock"; then
    fail "Cargo.lock names an external dependency"
fi

# --- sources ------------------------------------------------------------------------------------------------
# A first screen, so that a forbidden file is never even opened by the compiler (its errors quote file contents).
# The dep-info audit after the build is the authoritative check.
find "$dir/src" -name '*.rs' -type f >/dev/null || fail "cannot list sources"
find "$dir/src" -name '*.rs' -type f | while IFS= read -r src; do
    rel=${src#"$dir"/}
    flat=$(tr '\n\r\t' '   ' <"$src") # so that an attribute split over lines is still seen
    if grep -Eq '(^|[^A-Za-z0-9_])include[[:space:]]*!' "$src"; then
        fail "$rel: include! is not allowed (use modules under src/)"
    fi
    if grep -Eq '(^|[^A-Za-z0-9_])(option_)?env[[:space:]]*!' "$src"; then
        fail "$rel: env! and option_env! are not allowed"
    fi
    if printf '%s\n' "$flat" | grep -Eq '(\[|,)[[:space:]]*(r#)?path[[:space:]]*='; then
        fail "$rel: #[path] is not allowed"
    fi
    if printf '%s\n' "$flat" | grep -Eq 'link[[:space:]]*\([^]]*[^A-Za-z0-9_](name|kind|modifiers)[[:space:]]*='; then
        fail "$rel: linking native libraries is not allowed"
    fi
    if grep -Eq '(^|[^A-Za-z0-9_])(global_)?asm[[:space:]]*!|!\[[[:space:]]*feature[[:space:]]*\(' "$src"; then
        fail "$rel: inline assembly and nightly features are not allowed"
    fi
    uses=$(grep -Eo '(^|[^A-Za-z0-9_])include_(str|bytes)([^A-Za-z0-9_]|$)' "$src" | wc -l)
    literals=$(grep -Eo 'include_(str|bytes)!\("[^"\\]+"\)' "$src" || true)
    count=$(printf '%s' "$literals" | grep -c . || true)
    [ "$((uses))" -eq "$((count))" ] || fail "$rel: include_str!/include_bytes! take one literal relative path"
    printf '%s\n' "$literals" | while IFS= read -r use; do
        [ -n "$use" ] || continue
        p=${use#*\"}
        p=${p%\"*}
        case $p in /*) fail "$rel: absolute path in include: $p" ;; esac
        at=$(CDPATH='' cd -- "$(dirname "$src")/$(dirname "$p")" 2>/dev/null && pwd -P) || fail "$rel: missing $p"
        case $at/ in "$dir"/*) ;; *) fail "$rel: include escapes the submission: $p" ;; esac
    done || exit 1
done || exit 1

# --- build ----------------------------------------------------------------------------------------------------
command -v cargo >/dev/null 2>&1 || fail "cargo is not installed"
libdir=$(rustc --print sysroot)/lib/rustlib/wasm32-unknown-unknown/lib
if [ ! -d "$libdir" ]; then
    # Homebrew's rustc comes without this target and often precedes rustup's on PATH: use a rustup toolchain.
    for tc in "${RUSTUP_HOME:-${HOME:-}/.rustup}"/toolchains/stable* "${RUSTUP_HOME:-${HOME:-}/.rustup}"/toolchains/*; do
        [ -d "$tc/lib/rustlib/wasm32-unknown-unknown/lib" ] && [ -x "$tc/bin/cargo" ] || continue
        PATH="$tc/bin:$PATH"
        export PATH
        libdir="$tc/lib/rustlib/wasm32-unknown-unknown/lib"
        break
    done
fi
[ -d "$libdir" ] || fail "the wasm32-unknown-unknown target is not installed (rustup target add wasm32-unknown-unknown)"

build="$dir/target/arena"
# Leave no cargo build directory behind, also on failure: the league audit rejects a workspace that has one.
trap 'rm -rf "$build"; rmdir "$dir/target" 2>/dev/null || true' EXIT
rm -rf "$build"
rm -f "$dir/dist/$name.wasm" "$dir/dist/$name.wasm.sha256"
mkdir -p "$build/cargo-home" "$build/tmp" "$dir/dist"
us=$(printf '\037')
# No local paths in the published .wasm: std's panic locations point into the toolchain when rust-src is installed.
# The last matching remap wins, so the general prefix comes first.
flags="${HOME:+--remap-path-prefix=$HOME=/home${us}}--remap-path-prefix=$(rustc --print sysroot)=/rust"
flags="$flags${us}--remap-path-prefix=$dir=/bot${us}--remap-path-prefix=$sdk=/sdk${us}-Clink-arg=--max-memory=268435456"

# A clean environment: nothing of the builder's can be read at compile time, and no user flags or wrappers apply.
cd "$root"
env -i PATH="$PATH" HOME="${HOME:-$build/tmp}" \
    RUSTUP_HOME="${RUSTUP_HOME:-${HOME:-}/.rustup}" ${RUSTUP_TOOLCHAIN:+RUSTUP_TOOLCHAIN="$RUSTUP_TOOLCHAIN"} \
    CARGO_HOME="$build/cargo-home" CARGO_TARGET_DIR="$build" TMPDIR="$build/tmp" \
    CARGO_ENCODED_RUSTFLAGS="$flags" \
    cargo build --release --lib --locked --offline --target wasm32-unknown-unknown \
    --manifest-path "$dir/Cargo.toml" || fail "cargo build failed"

# --- audit: what did the compiler actually read? -------------------------------------------------------------
release="$build/wasm32-unknown-unknown/release"
# cargo keeps rustc's dep-info under deps/ (older) or build/<package>/<hash>/out/ (newer): read every *.d, and
# fail when the bot's own entry point is in none of them, so that a layout change never skips the audit.
depinfo="$build/tmp/depinfo"
inputs="$build/tmp/inputs"
find "$release" -name '*.d' -type f -exec cat {} + >"$depinfo" || fail "cannot read dep-info"
# rustc writes one "path:" line for every input file.
sed -n 's/^\([^#].*\):$/\1/p' "$depinfo" | sed 's/\\ / /g' >"$inputs"
grep -Fxq -e src/lib.rs -e "$dir/src/lib.rs" "$inputs" || fail "rustc's dep-info was not found; cannot audit the build"
if grep '^# env-dep:' "$depinfo" | grep -Ev '^# env-dep:CARGO_' >&2; then
    fail "the source reads environment variables at compile time"
fi
while IFS= read -r input; do
    case $input in /*) ;; *) input="$dir/$input" ;; esac
    at=$(CDPATH='' cd -- "$(dirname "$input")" && pwd -P)/$(basename "$input")
    [ ! -L "$at" ] || fail "the build read a symlink: $input"
    case $at in
    "$dir"/target/* | "$dir"/dist/*) fail "the build read a generated file: $input" ;;
    "$dir"/* | "$sdk"/*) ;;
    *) fail "the build read a file outside the submission and the SDK: $input" ;;
    esac
done <"$inputs"

set -- "$release"/*.wasm
[ $# -eq 1 ] && [ -f "$1" ] || fail "expected exactly one .wasm in $release"
cp "$1" "$dir/dist/$name.wasm"
chmod 644 "$dir/dist/$name.wasm"
cd "$dir/dist"
if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$name.wasm" >"$name.wasm.sha256"
else
    shasum -a 256 "$name.wasm" >"$name.wasm.sha256"
fi
echo "built $dir/dist/$name.wasm ($(wc -c <"$name.wasm" | tr -d ' ') bytes, sha256 $(cut -d' ' -f1 "$name.wasm.sha256"))"
