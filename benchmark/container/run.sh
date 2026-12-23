#!/bin/sh
# Run one benchmark command inside a container (Docker or Podman):
#
#   sh benchmark/container/run.sh python devrun/run_dev.py --tool claude --model sonnet ...
#
# The command starts in benchmark/, or in the current directory when that is below benchmark/.
# Only this repository is mounted. See README.md for what the container does and does not protect.
set -eu

die() {
    echo "run.sh: $*" >&2
    exit 2
}

[ $# -gt 0 ] || die "usage: sh benchmark/container/run.sh COMMAND [ARG...]"

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd -P)
BENCH=$(dirname "$SCRIPT_DIR")
REPO=$(dirname "$BENCH")
HOME_DIR=$(cd "${HOME:-/}" 2>/dev/null && pwd -P) || HOME_DIR=/

case "$HOME_DIR/" in
    "${REPO%/}"/*) die "refusing to mount $REPO: it is or contains your home directory" ;;
esac
case "$REPO" in
    *:* | *,*) die "the repository path may not contain ':' or ',': $REPO" ;;
esac

RT=${BENCH_CONTAINER_RUNTIME:-}
if [ -z "$RT" ]; then
    if command -v docker >/dev/null 2>&1; then
        RT=docker
    elif command -v podman >/dev/null 2>&1; then
        RT=podman
    else
        die "neither docker nor podman found"
    fi
fi
IMAGE=${BENCH_CONTAINER_IMAGE:-bgrsibench-agent:latest}
IMAGE_ID=$("$RT" image inspect --format '{{.Id}}' "$IMAGE" 2>/dev/null) || die \
    "cannot inspect image $IMAGE (is the $RT daemon running?). Build it with:
    cd $BENCH && $RT build -f container/Dockerfile.agent --build-arg BENCH_UID=$(id -u) -t $IMAGE ."

# Resource limits: [defaults] of common/resource_caps.toml unless overridden.
default_cap() {
    sed -n '/^\[defaults\]/,/^\[\[/s/^'"$1"'[[:space:]]*=[[:space:]]*\([0-9.]*\).*/\1/p' \
        "$BENCH/common/resource_caps.toml" | head -n 1
}
MEMORY=${BENCH_CONTAINER_MEMORY:-$(default_cap mem_cap_gb)g}
CPUS=${BENCH_CONTAINER_CPUS:-$(default_cap max_cores)}
PIDS=${BENCH_CONTAINER_PIDS:-4096}
# the runtime rejects more CPUs than its machine has
case "$RT" in
    *podman*) NCPU=$("$RT" info --format '{{.Host.CPUs}}' 2>/dev/null) || NCPU= ;;
    *) NCPU=$("$RT" info --format '{{.NCPU}}' 2>/dev/null) || NCPU= ;;
esac
if [ -n "$NCPU" ] && awk "BEGIN { exit !($CPUS > $NCPU) }"; then
    CPUS=$NCPU
fi

# API keys and settings forwarded into the container, by name: their values never reach argv.
FORWARD="ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN ANTHROPIC_BASE_URL CLAUDE_CODE_OAUTH_TOKEN
OPENAI_API_KEY OPENAI_BASE_URL CODEX_API_KEY GEMINI_API_KEY GOOGLE_API_KEY OPENROUTER_API_KEY
MISTRAL_API_KEY XAI_API_KEY DEEPSEEK_API_KEY GROQ_API_KEY HTTP_PROXY HTTPS_PROXY NO_PROXY
http_proxy https_proxy no_proxy BENCH_SEED_KEY_FILE
$(printf '%s' "${BENCH_CONTAINER_ENV:-}" | tr ',' ' ')"

# The user's command stays at the front of "$@" while the runtime's arguments are appended after
# it; it is rotated to the end below.
ncmd=$#
set -- "$@" run --rm -i --init \
    --read-only \
    --cap-drop ALL \
    --security-opt no-new-privileges \
    --pids-limit "$PIDS" \
    --memory "$MEMORY" \
    --memory-swap "$MEMORY" \
    --cpus "$CPUS" \
    --shm-size 1g \
    --network "${BENCH_CONTAINER_NETWORK:-bridge}" \
    --tmpfs /tmp:rw,exec,nosuid,nodev,mode=1777 \
    --tmpfs /var/tmp:rw,exec,nosuid,nodev,mode=1777 \
    --tmpfs /home/bench:rw,exec,nosuid,nodev,mode=1777

if [ -t 0 ] && [ -t 1 ]; then
    set -- "$@" -t
fi
if [ "${BENCH_CONTAINER_GPUS:-}" = 1 ]; then
    set -- "$@" --gpus all
fi

# Run as the invoking user, so files written into the repository stay theirs. In rootless Docker
# that user is uid 0 inside the container.
ROOTLESS_UID0=
case "$RT" in
    *podman*)
        # SELinux would block the bind mount; relabelling the user's files is not wanted either.
        set -- "$@" --security-opt label=disable --user "$(id -u):$(id -g)"
        [ "$(id -u)" = 0 ] || set -- "$@" --userns keep-id
        ;;
    *)
        case $("$RT" info --format '{{.SecurityOptions}}' 2>/dev/null) in
            *rootless*)
                ROOTLESS_UID0=1
                set -- "$@" --user 0:0 -e IS_SANDBOX=1
                ;;
            *) set -- "$@" --user "$(id -u):$(id -g)" ;;
        esac
        ;;
esac

set -- "$@" -v "$REPO:$REPO"
# A Linux build of the Rust referee must not replace the Mac one.
if [ "$(uname -s)" = Darwin ] && [ -d "$BENCH/rust_games/referee" ]; then
    mkdir -p "$BENCH/rust_games/referee/bin" "$BENCH/rust_games/referee/target"
    for dir in bin target; do
        set -- "$@" --tmpfs "$BENCH/rust_games/referee/$dir:rw,exec,nosuid,nodev,mode=1777"
    done
fi
# Read-only inside the writable repository: what the host executes on your next invocation.
set -- "$@" -v "$SCRIPT_DIR:$SCRIPT_DIR:ro"
if [ -e "$REPO/.git" ]; then
    set -- "$@" -v "$REPO/.git:$REPO/.git:ro"
fi

# Hide secrets/ directories, .env files and the host's Python environments.
[ -e "$BENCH/.venv" ] || [ -L "$BENCH/.venv" ] || mkdir "$BENCH/.venv"
HIDDEN=$(find "$REPO" \( -name target -o -name node_modules \) -prune \
    -o \( -name secrets -o -name .venv \) -prune -print \
    -o \( -name .env -o -name '.env.*' \) -print)
while IFS= read -r path; do
    [ -n "$path" ] || continue
    if [ -L "$path" ]; then
        # a link that leaves the repository dangles inside the container; one that stays in it
        # is covered at its target
        target=$(cd "$path" 2>/dev/null && pwd -P) || continue
        case "$target/" in
            "$REPO"/*) path=$target ;;
            *) continue ;;
        esac
    fi
    if [ -d "$path" ]; then
        set -- "$@" --tmpfs "$path:rw,exec,nosuid,nodev,mode=1777"
    elif [ -f "$path" ]; then
        set -- "$@" -v "/dev/null:$path:ro"
    fi
done <<LIST
$HIDDEN
LIST

FORWARDED=
for name in $FORWARD; do
    case "$name" in
        [0-9]* | *[!A-Za-z0-9_]*) die "BENCH_CONTAINER_ENV takes variable names only, got '$name'" ;;
    esac
    if eval "[ -n \"\${$name+set}\" ]"; then
        export "${name?}"
        set -- "$@" -e "$name"
        FORWARDED="${FORWARDED:+$FORWARDED }$name"
    fi
done

WORKDIR=$BENCH
case "$(pwd -P)/" in
    "$BENCH"/*) WORKDIR=$(pwd -P) ;;
esac

set -- "$@" \
    -e BENCH_IN_CONTAINER=1 \
    -e "BENCH_CONTAINER_RUNTIME=$(basename "$RT")" \
    -e "BENCH_CONTAINER_IMAGE=$IMAGE" \
    -e "BENCH_CONTAINER_IMAGE_ID=$IMAGE_ID" \
    -e "BENCH_CONTAINER_FORWARDED=$FORWARDED" \
    -e HOME=/home/bench \
    -e USER="$([ -n "$ROOTLESS_UID0" ] && echo root || echo bench)" \
    -e CARGO_HOME=/home/bench/.cargo \
    -e CARGO_TARGET_DIR="$BENCH/scratch/container-target" \
    -w "$WORKDIR" \
    "$IMAGE" /bin/sh "$SCRIPT_DIR/entrypoint.sh" "$BENCH"

i=0
while [ "$i" -lt "$ncmd" ]; do
    set -- "$@" "$1"
    shift
    i=$((i + 1))
done

exec "$RT" "$@"
