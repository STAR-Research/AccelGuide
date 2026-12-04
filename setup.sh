#!/usr/bin/env bash
#
# setup.sh -- one-shot environment setup for the Scout (AccelGuide) artifact.
#
# By default, installs only what the evaluation needs: the Python packages
# used to analyze the provided traces, and a check that the traces are in
# data/. Collecting new traces is a customization; pass --with-collection
# to also run steps 2-7:
#
#   1. deps       Install packages (Ubuntu/Debian via apt; pip otherwise
#                 for the analysis-only install).
#   2. grpc       Use the distro's gRPC, or build a pinned gRPC from source
#                 into ./deps/grpc (no system-wide install).
#   3. repair     Restore executable bits and generated files that zip
#                 downloads and .gitignore rules drop.
#   4. build      Build the KVS client, Memcached, MICA, and Redis
#                 (apps/build_all.sh).
#   5. hugepages  Reserve 2 MB hugepages and mount hugetlbfs for MICA.
#   6. perf       Install perf, relax perf_event_paranoid, and check that
#                 the CPU exposes LBR.
#   7. check      (opt-in, --check) Start each server and run a short
#                 benchmark through the gRPC client.
#
# Settings that later scripts need are written to ./accelguide-env.sh;
# `source accelguide-env.sh` before rebuilding or profiling by hand.
#
# Steps 5 and 6 change kernel settings (hugepages, perf_event_paranoid)
# until the next reboot. Nothing is made persistent.

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APPS_DIR="$ROOT_DIR/apps"
DEPS_DIR="$ROOT_DIR/deps"
ENV_FILE="$ROOT_DIR/accelguide-env.sh"
LOG_FILE="$ROOT_DIR/setup.log"

# ---------------------------------------------------------------- defaults
GRPC_MODE="auto"                 # auto | system | source
GRPC_VERSION="v1.62.2"           # used with --grpc source
JOBS="$(nproc)"
MICA_THREADS="${MICA_THREADS:-4}"        # must match profile_servers.sh
MICA_SHM_DIR="${MICA_SHM_DIR:-/mnt/huge}"
WITH_COLLECTION=0
DO_DEPS=1; DO_BUILD=1; DO_HUGEPAGES=1; DO_PERF=1; DO_CHECK=0

usage() {
    cat <<EOF
Usage: ./setup.sh [options]

By default, installs the Python packages needed to analyze the provided
traces and checks that the traces are in data/.

  --no-deps            Skip package installation.
  -h, --help           Show this help.

Customization: set up this machine to collect new traces.
  --with-collection    Also build the services, reserve hugepages, and set
                       up perf. The options below apply only with it.
  --grpc MODE          gRPC source: auto (default), system, or source.
                       auto uses the distro package if it ships CMake
                       config files, and builds from source otherwise.
  --grpc-version TAG   gRPC tag for --grpc source (default: $GRPC_VERSION).
  --jobs N             Parallel build jobs (default: $JOBS).
  --mica-threads N     MICA server threads; MICA needs 4 GB of hugepages
                       per thread (default: $MICA_THREADS).
  --mica-shm-dir DIR   hugetlbfs mount point for MICA (default: $MICA_SHM_DIR).
  --no-build           Skip building the services.
  --no-hugepages       Skip hugepage reservation and mount.
  --no-perf            Skip perf installation and LBR check.
  --check              After building, smoke-test each server with a
                       short benchmark (needs hugepages for MICA).

Environment variables MICA_THREADS and MICA_SHM_DIR are also honored.
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --grpc)          GRPC_MODE="$2"; shift 2 ;;
        --grpc-version)  GRPC_VERSION="$2"; shift 2 ;;
        --jobs)          JOBS="$2"; shift 2 ;;
        --mica-threads)  MICA_THREADS="$2"; shift 2 ;;
        --mica-shm-dir)  MICA_SHM_DIR="$2"; shift 2 ;;
        --no-deps)       DO_DEPS=0; shift ;;
        --no-build)      DO_BUILD=0; shift ;;
        --no-hugepages)  DO_HUGEPAGES=0; shift ;;
        --no-perf)       DO_PERF=0; shift ;;
        --check)         DO_CHECK=1; shift ;;
        --with-collection) WITH_COLLECTION=1; shift ;;
        -h|--help)       usage; exit 0 ;;
        *) echo "Unknown option: $1" >&2; usage; exit 1 ;;
    esac
done

case "$GRPC_MODE" in auto|system|source) ;; *)
    echo "ERROR: --grpc must be auto, system, or source" >&2; exit 1 ;;
esac
if [[ $WITH_COLLECTION -eq 0 ]]; then
    if [[ $DO_CHECK -eq 1 ]]; then
        echo "ERROR: --check tests the services used for collection; add --with-collection." >&2
        exit 1
    fi
    DO_BUILD=0; DO_HUGEPAGES=0; DO_PERF=0; GRPC_MODE="none"
fi

# ---------------------------------------------------------------- helpers
: >"$LOG_FILE"
step()  { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
info()  { printf '    %s\n' "$*"; }
warn()  { printf '    \033[33mWARNING:\033[0m %s\n' "$*"; WARNINGS+=("$*"); }
die()   { printf '\n\033[31mERROR:\033[0m %s\n' "$*" >&2; printf '       (details in %s)\n' "$LOG_FILE" >&2; exit 1; }
# Run a command, sending its output to the log; show the tail on failure.
run()   { if ! "$@" >>"$LOG_FILE" 2>&1; then tail -n 25 "$LOG_FILE" >&2; die "command failed: $*"; fi; }
WARNINGS=()
CHECK_FAILED=0

if [[ $EUID -eq 0 ]]; then
    SUDO=""
    [[ $WITH_COLLECTION -eq 1 ]] && warn "running as root; build outputs will be owned by root."
else
    SUDO="sudo"
    if [[ $WITH_COLLECTION -eq 1 ]] || { [[ $DO_DEPS -eq 1 ]] && command -v apt-get >/dev/null; }; then
        command -v sudo >/dev/null || die "sudo is required for package installation and kernel settings."
    fi
fi

# Grow a list of CMake prefixes for find_package(gRPC/Protobuf).
CMAKE_PREFIXES=""

# ---------------------------------------------------------------- 1. deps
APT_BASE=(build-essential cmake git autoconf automake libtool pkg-config
          libevent-dev libhugetlbfs-dev zlib1g-dev libboost-iostreams-dev
          libssl-dev python3 python3-numpy python3-matplotlib python3-seaborn)
APT_GRPC=(libgrpc++-dev libprotobuf-dev protobuf-compiler protobuf-compiler-grpc)

grpc_system_usable() {
    # Debian/Ubuntu gRPC packages ship gRPCConfig.cmake on recent releases only.
    compgen -G "/usr/lib/*/cmake/grpc/gRPCConfig.cmake" >/dev/null ||
    compgen -G "/usr/lib/cmake/grpc/gRPCConfig.cmake" >/dev/null
}

if [[ $DO_DEPS -eq 1 ]]; then
    step "Installing packages"
    if ! command -v apt-get >/dev/null; then
        if [[ $WITH_COLLECTION -eq 1 ]]; then
            die "automatic installation for trace collection supports Ubuntu/Debian
       (apt) only. Install the packages listed in COLLECTION.md,
       then rerun with --no-deps."
        fi
        info "no apt; installing Python packages with pip --user"
        python3 -m pip --version >/dev/null 2>&1 ||
            die "neither apt nor pip is available. Install Python 3 with pip,
       or install numpy, matplotlib, and seaborn yourself, then rerun with --no-deps."
        run python3 -m pip install --user numpy matplotlib seaborn
    elif [[ $GRPC_MODE == "none" ]]; then
        pkgs=(python3 python3-numpy python3-matplotlib python3-seaborn)
    else
        pkgs=("${APT_BASE[@]}")
        # Try the distro gRPC unless the user asked for a source build.
        [[ $GRPC_MODE != "source" ]] && pkgs+=("${APT_GRPC[@]}")
    fi
    if command -v apt-get >/dev/null; then
        info "apt-get install ${pkgs[*]}"
        run $SUDO apt-get update
        run $SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y "${pkgs[@]}"
    fi
fi

# ---------------------------------------------------------------- analysis check
step "Checking the analysis environment"
if python3 -c "import numpy, matplotlib, seaborn" >>"$LOG_FILE" 2>&1; then
    info "python3 ($(python3 -c 'import sys; print(sys.version.split()[0])')) has numpy, matplotlib, and seaborn"
else
    die "python3 on your PATH ($(command -v python3)) cannot import numpy, matplotlib,
       and seaborn. If you use conda or a virtualenv, install them there."
fi
missing_traces=()
for p in redis mica memcached; do
    [[ -s "$ROOT_DIR/data/${p}_function.txt" ]] || missing_traces+=("${p}_function.txt")
done
if (( ${#missing_traces[@]} == 0 )); then
    info "provided traces found in data/"
else
    warn "data/ is missing provided traces: ${missing_traces[*]}. Download them as
             described in the artifact appendix before running ./run_all.sh."
fi

# ---------------------------------------------------------------- 2. grpc
build_grpc_from_source() {
    local src="$DEPS_DIR/grpc-src" prefix="$DEPS_DIR/grpc"
    if [[ -f "$prefix/lib/cmake/grpc/gRPCConfig.cmake" ]]; then
        info "found existing gRPC build in $prefix"
        return
    fi
    info "building gRPC $GRPC_VERSION from source into $prefix"
    info "(this takes 20-60 minutes depending on core count)"
    mkdir -p "$DEPS_DIR"
    if [[ ! -d "$src/.git" ]]; then
        run git clone --depth 1 --branch "$GRPC_VERSION" --recurse-submodules \
            --shallow-submodules https://github.com/grpc/grpc "$src"
    fi
    mkdir -p "$src/cmake/build"
    # PIC is required: the Memcached and Redis ports link gRPC into
    # shared libraries.
    run cmake -S "$src" -B "$src/cmake/build" \
        -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_INSTALL_PREFIX="$prefix" \
        -DCMAKE_POSITION_INDEPENDENT_CODE=ON \
        -DgRPC_INSTALL=ON -DgRPC_BUILD_TESTS=OFF \
        -DRE2_BUILD_TESTING=OFF -DABSL_BUILD_TESTING=OFF \
        -DgRPC_BUILD_CSHARP_EXT=OFF \
        -DgRPC_BUILD_GRPC_CSHARP_PLUGIN=OFF \
        -DgRPC_BUILD_GRPC_NODE_PLUGIN=OFF \
        -DgRPC_BUILD_GRPC_OBJECTIVE_C_PLUGIN=OFF \
        -DgRPC_BUILD_GRPC_PHP_PLUGIN=OFF \
        -DgRPC_BUILD_GRPC_PYTHON_PLUGIN=OFF \
        -DgRPC_BUILD_GRPC_RUBY_PLUGIN=OFF
    run cmake --build "$src/cmake/build" --target install -j "$JOBS"
}

if [[ $GRPC_MODE != "none" && $DO_BUILD -eq 1 ]]; then
    step "Setting up gRPC"
    if [[ $GRPC_MODE == "auto" ]]; then
        if grpc_system_usable; then GRPC_MODE="system"; else GRPC_MODE="source"; fi
        info "auto-selected: $GRPC_MODE"
    fi
    if [[ $GRPC_MODE == "system" ]]; then
        grpc_system_usable || die "distro gRPC has no CMake config files; use --grpc source."
        if grep -q 'find_package(Protobuf CONFIG REQUIRED)' "$APPS_DIR/common.cmake"; then
            die "apps/common.cmake requires protobuf's CMake config, which distro
       packages do not ship. Apply the artifact's common.cmake fix, or use
       --grpc source."
        fi
        info "using distro gRPC"
    else
        build_grpc_from_source
        CMAKE_PREFIXES="$DEPS_DIR/grpc"
    fi
fi

# Keep a source-built gRPC on the CMake path even when this run skips the
# gRPC step (e.g., rerunning with --no-build), so accelguide-env.sh stays valid.
if [[ -z "$CMAKE_PREFIXES" && -f "$DEPS_DIR/grpc/lib/cmake/grpc/gRPCConfig.cmake" ]]; then
    CMAKE_PREFIXES="$DEPS_DIR/grpc"
fi

# ---------------------------------------------------------------- 3. repair
if [[ $DO_BUILD -eq 1 ]]; then
    step "Checking source tree"
    # Archives created without Unix permissions drop executable bits.
    n=0
    while IFS= read -r -d '' f; do
        if [[ ! -x "$f" ]] && head -c2 "$f" 2>/dev/null | grep -q '#!'; then
            chmod +x "$f"; n=$((n + 1))
        fi
    done < <(find "$ROOT_DIR" -path "$DEPS_DIR" -prune -o -type f -print0)
    info "restored executable bit on $n script(s)"
    # jemalloc's .gitignore excludes its generated configure script.
    jem="$APPS_DIR/redis_grpc/redis-stable/deps/jemalloc"
    if [[ -d "$jem" && ! -f "$jem/configure" ]]; then
        info "generating Redis's jemalloc configure script"
        (cd "$jem" && run autoconf)
    fi
fi

# ---------------------------------------------------------------- env file
cat >"$ENV_FILE" <<EOF
# Generated by setup.sh. Source this before rebuilding or profiling by hand.
export MICA_THREADS="$MICA_THREADS"
export MICA_SHM_DIR="$MICA_SHM_DIR"
EOF
if [[ -n "$CMAKE_PREFIXES" ]]; then
    echo "export CMAKE_PREFIX_PATH=\"$CMAKE_PREFIXES\${CMAKE_PREFIX_PATH:+:\$CMAKE_PREFIX_PATH}\"" >>"$ENV_FILE"
fi
# shellcheck source=/dev/null
source "$ENV_FILE"

# ---------------------------------------------------------------- 4. build
if [[ $DO_BUILD -eq 1 ]]; then
    step "Building services (log: $LOG_FILE)"
    run bash "$APPS_DIR/build_all.sh"
    for b in kvs_client_grpc/build/grpc_kvs_client memcached_grpc/memcached/memcached \
             mica_grpc/build/mica_server redis_grpc/redis-stable/src/redis-server; do
        [[ -x "$APPS_DIR/$b" ]] || die "expected binary missing after build: apps/$b"
        info "built apps/$b"
    done
fi

# ---------------------------------------------------------------- 5. hugepages
if [[ $DO_HUGEPAGES -eq 1 ]]; then
    step "Reserving hugepages for MICA"
    need=$((2048 * MICA_THREADS))          # 2048 x 2 MB = 4 GB per thread
    have=$(awk '/HugePages_Total/ {print $2}' /proc/meminfo)
    if (( have < need )); then
        info "requesting $need 2 MB pages ($((need * 2 / 1024)) GB)"
        echo "$need" | $SUDO tee /proc/sys/vm/nr_hugepages >/dev/null || true
        have=$(awk '/HugePages_Total/ {print $2}' /proc/meminfo)
    fi
    info "$have hugepages reserved"
    if (( have < need )); then
        fit=$((have / 2048))
        warn "only $have of $need hugepages available. MICA can run with
             MICA_THREADS=$fit on this machine (rerun with --mica-threads $fit),
             or reserve hugepages at boot (hugepages=$need on the kernel command line)."
    fi
    $SUDO mkdir -p "$MICA_SHM_DIR"
    if ! mountpoint -q "$MICA_SHM_DIR"; then
        run $SUDO mount -t hugetlbfs -o "uid=$(id -u),gid=$(id -g),mode=0755" nodev "$MICA_SHM_DIR"
    fi
    info "hugetlbfs mounted at $MICA_SHM_DIR"
fi

# ---------------------------------------------------------------- 6. perf
if [[ $DO_PERF -eq 1 ]]; then
    step "Setting up perf"
    if ! perf --version >/dev/null 2>&1; then
        if [[ $DO_DEPS -eq 1 ]] && command -v apt-get >/dev/null; then
            run $SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y linux-tools-common
            $SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y "linux-tools-$(uname -r)" >>"$LOG_FILE" 2>&1 ||
            $SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y linux-tools-generic >>"$LOG_FILE" 2>&1 || true
        fi
    fi
    if perf --version >/dev/null 2>&1; then
        info "$(perf --version)"
        paranoid=$(cat /proc/sys/kernel/perf_event_paranoid)
        if (( paranoid > 0 )); then
            run $SUDO sysctl -w kernel.perf_event_paranoid=0
            info "set kernel.perf_event_paranoid=0 (was $paranoid; resets on reboot)"
        fi
        tmp="$(mktemp /tmp/accelguide_lbr.XXXXXX)"
        if perf record -q -j any_call,any_ret -e cycles -o "$tmp" -- sleep 0.2 >>"$LOG_FILE" 2>&1; then
            info "LBR call/return sampling works on this machine"
        else
            warn "perf cannot record branch stacks (LBR) here. This is expected on
             VMs and non-Intel CPUs. You can still run the analysis on the
             provided traces; collecting new traces needs bare-metal Intel."
        fi
        rm -f "$tmp"
    else
        warn "perf is not available for kernel $(uname -r). Install the matching
             linux-tools package to collect new traces; analysis of the provided
             traces does not need perf."
    fi
fi

# ---------------------------------------------------------------- 7. check
smoke_test() {
    local name="$1" ldpath="$2"; shift 2
    local logdir="$APPS_DIR/logs" fifo cl sp cp ok=0 _
    mkdir -p "$logdir"
    fifo="$(mktemp -u /tmp/accelguide_fifo.XXXXXX)"; mkfifo "$fifo"
    cl="$logdir/${name}_check_client.log"
    LD_LIBRARY_PATH="$ldpath" "$@" >"$logdir/${name}_check_server.log" 2>&1 &
    sp=$!
    sleep 5
    "$APPS_DIR/kvs_client_grpc/build/grpc_kvs_client" -t 1 <"$fifo" >"$cl" 2>&1 &
    cp=$!
    exec 4>"$fifo"
    printf 'benchmark 1 2000 %s %s 20 10000\n' "$DATASET" "$logdir/${name}_check.dst" >&4
    for _ in $(seq 1 60); do
        grep -q 'benchmark finished' "$cl" 2>/dev/null && { ok=1; break; }
        kill -0 "$sp" 2>/dev/null || break
        sleep 1
    done
    exec 4>&-
    kill "$cp" "$sp" 2>/dev/null || true
    wait "$cp" "$sp" 2>/dev/null || true
    rm -f "$fifo"
    local failed; failed=$(grep -c 'RPC failed' "$cl" 2>/dev/null || true)
    if [[ $ok -eq 1 && ${failed:-0} -eq 0 ]]; then
        info "$name: OK (2000 requests, 0 failed)"
    else
        warn "$name: benchmark did not complete cleanly (${failed:-0} failed RPCs);
             see $logdir/${name}_check_*.log"
        CHECK_FAILED=1
    fi
}

if [[ $DO_CHECK -eq 1 ]]; then
    step "Smoke-testing the services"
    # gRPC honors proxy variables even for local Unix sockets.
    unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY grpc_proxy all_proxy ALL_PROXY
    DATASET="$APPS_DIR/kvs_client_grpc/build/kvs_dataset.data"
    if [[ ! -f "$DATASET" ]]; then
        run python3 "$APPS_DIR/kvs_client_grpc/gen_dataset.py" "$DATASET" 100000 16 32 _ +
    fi
    mc_args=(); [[ $EUID -eq 0 ]] && mc_args=(-u root)
    smoke_test memcached "$APPS_DIR/memcached_grpc/build" \
        "$APPS_DIR/memcached_grpc/memcached/memcached" "${mc_args[@]}"
    smoke_test redis "$APPS_DIR/redis_grpc/build" \
        "$APPS_DIR/redis_grpc/redis-stable/src/redis-server"
    if mountpoint -q "$MICA_SHM_DIR" &&
       (( $(awk '/HugePages_Total/ {print $2}' /proc/meminfo) >= 2048 )); then
        smoke_test mica "" "$APPS_DIR/mica_grpc/build/mica_server" --threads 1
    else
        warn "mica: skipped (needs hugetlbfs at $MICA_SHM_DIR and >= 2048 hugepages)"
    fi
fi

# ---------------------------------------------------------------- summary
step "Done"
[[ $WITH_COLLECTION -eq 1 ]] && info "Collection settings saved to accelguide-env.sh (source it before manual collection steps)."
if (( ${#WARNINGS[@]} > 0 )); then
    printf '\n    %d warning(s) above; summary:\n' "${#WARNINGS[@]}"
    for w in "${WARNINGS[@]}"; do printf '      - %s\n' "${w%%$'\n'*}"; done
fi
cat <<EOF

    Next step:
      ./run_all.sh                analyze the provided traces (all experiments)
EOF
if [[ $WITH_COLLECTION -eq 1 ]]; then
    cat <<EOF
      ./run_all.sh --collect      customization: collect and analyze new traces
EOF
fi

exit "$CHECK_FAILED"
