#!/usr/bin/env bash

set -euo pipefail
IFS=$'\n\t'

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
NUM_PROCS="$(nproc)"

build_project() {
    local name="$1"
    local dir="$2"
    local build_dir="$3"

    printf '\n=== Building %s ===\n' "${name}"
    mkdir -p "$build_dir"
    pushd "$build_dir" >/dev/null
    cmake ..
    make -j"$NUM_PROCS"
    popd >/dev/null
}

if ! command -v cmake >/dev/null 2>&1; then
    echo "ERROR: cmake is not installed."
    exit 1
fi

if ! command -v python3 >/dev/null 2>&1; then
    echo "ERROR: python3 is not installed."
    exit 1
fi

# Build order is important because the other apps depend on kvs_client_grpc generated protobuf files.
build_project "kvs_client_grpc" "$ROOT_DIR/kvs_client_grpc" "$ROOT_DIR/kvs_client_grpc/build"
build_project "memcached-grpc" "$ROOT_DIR/memcached_grpc" "$ROOT_DIR/memcached_grpc/build"
build_project "mica_grpc" "$ROOT_DIR/mica_grpc" "$ROOT_DIR/mica_grpc/build"
build_project "redis_grpc" "$ROOT_DIR/redis_grpc" "$ROOT_DIR/redis_grpc/build"

printf '\nAll apps built successfully.\n'
