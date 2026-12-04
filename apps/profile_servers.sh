#!/usr/bin/env bash

set -euo pipefail
IFS=$'\n\t'

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ACCELGUIDE_PY="$ROOT_DIR/../accelguide.py"
CLIENT_BIN="$ROOT_DIR/kvs_client_grpc/build/grpc_kvs_client"
DATASET="$ROOT_DIR/kvs_client_grpc/build/kvs_dataset.data"
DST_FILE="$ROOT_DIR/kvs_client_grpc/build/benchmark.dst"
LOG_DIR="$ROOT_DIR/logs"
FIFO_FILE="$ROOT_DIR/client.fifo"
RECORD_INTERVAL="${RECORD_INTERVAL:-60}"   # seconds of profiling per service
TRACE_DIR="${TRACE_DIR:-$ROOT_DIR/../data}"   # where collected traces are written
BENCHMARK_CMD="benchmark 1 10000 $DATASET $DST_FILE 20 10000"
MICA_THREADS="${MICA_THREADS:-4}"   # MICA needs 4 GB of 2 MB hugepages per thread
export MICA_SHM_DIR="${MICA_SHM_DIR:-/mnt/huge}"   # hugetlbfs mount used by MICA

# gRPC honors proxy variables even for the local Unix socket used here.
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY grpc_proxy all_proxy ALL_PROXY

mkdir -p "$LOG_DIR"
mkdir -p "$(dirname "$DATASET")"

if [[ ! -f "$ACCELGUIDE_PY" ]]; then
    echo "ERROR: accelguide.py not found at $ACCELGUIDE_PY"
    exit 1
fi

check_perf_permissions() {
    if [[ -n "${PERF_PERMISSIONS_OK-}" ]]; then
        return
    fi

    if ! command -v perf >/dev/null 2>&1; then
        echo "ERROR: perf is required to run accelguide profiling."
        exit 1
    fi

    local perf_check_file
    perf_check_file="$(mktemp /tmp/profile_servers_perf_check.XXXXXX.data)"
    if ! perf record -p $$ -o "$perf_check_file" -- sleep 1 >/dev/null 2>&1; then
        rm -f "$perf_check_file"
        echo "ERROR: current user cannot run perf record without sudo."
        echo "To avoid sudo, configure perf permissions for your user before rerunning this script."
        echo "Options include:"
        echo "  sudo sysctl -w kernel.perf_event_paranoid=0"
        echo "  sudo setcap cap_perfmon,cap_sys_admin+ep \"$(command -v perf)\""
        echo "  add your user to the perf_event group if your distro supports it."
        echo "Then run this script as a normal user; no sudo is required for the rest of the workflow."
        exit 1
    fi
    rm -f "$perf_check_file"
    PERF_PERMISSIONS_OK=1
}

run_accelguide() {
    check_perf_permissions
    sudo python3 "$ACCELGUIDE_PY" "$@"
}

if [[ ! -x "$CLIENT_BIN" ]]; then
    echo "ERROR: KVS client binary not found at $CLIENT_BIN"
    echo "Build kvs_client_grpc first in its build subdirectory."
    exit 1
fi

if [[ ! -f "$DATASET" ]]; then
    echo "Generating dataset at $DATASET"
    python3 "$ROOT_DIR/kvs_client_grpc/gen_dataset.py" "$DATASET" 100000 16 32 _ +
fi

if [[ ! -p "$FIFO_FILE" ]]; then
    rm -f "$FIFO_FILE"
    mkfifo "$FIFO_FILE"
fi

kill_background() {
    if [[ -n "${CLIENT_PID-}" ]] && kill -0 "$CLIENT_PID" >/dev/null 2>&1; then
        echo "Stopping client PID $CLIENT_PID"
        kill -INT "$CLIENT_PID" || true
        wait "$CLIENT_PID" 2>/dev/null || true
    fi
    if [[ -n "${SERVER_PID-}" ]] && kill -0 "$SERVER_PID" >/dev/null 2>&1; then
        echo "Stopping server PID $SERVER_PID"
        kill "$SERVER_PID" || true
        wait "$SERVER_PID" 2>/dev/null || true
    fi
}
trap kill_background EXIT

start_server() {
    local name="$1"
    local path="$2"
    local ldpath="$3"
    shift 3
    local extra_args=("$@")
    local log_file="$LOG_DIR/${name}.log"

    if [[ ! -x "$path" ]]; then
        echo "ERROR: Server executable not found: $path"
        exit 1
    fi

    echo "Starting $name server..."
    if [[ -n "$ldpath" ]]; then
        LD_LIBRARY_PATH="$ldpath" nohup "$path" "${extra_args[@]}" >"$log_file" 2>&1 &
    else
        nohup "$path" "${extra_args[@]}" >"$log_file" 2>&1 &
    fi
    SERVER_PID=$!
    sleep 3
    echo "$name server started with PID $SERVER_PID (log: $log_file)"
}

start_client() {
    local name="$1"
    local log_file="$LOG_DIR/${name}_client.log"

    echo "Starting KVS client..."
    "$CLIENT_BIN" -t 1 <"$FIFO_FILE" >"$log_file" 2>&1 &
    CLIENT_PID=$!
    sleep 2
    exec 3>"$FIFO_FILE"
    FIFO_OPENED=1
    echo "Client started with PID $CLIENT_PID (log: $log_file)"
}

send_command() {
    local command="$1"
    echo "Sending command to client: $command"
    printf '%s\n' "$command" >&3
}

wait_for_benchmark_finish() {
    local name="$1"
    local log_file="$LOG_DIR/${name}_client.log"
    echo "Waiting for benchmark completion in $log_file"

    for i in $(seq 1 120); do
        if grep -q 'benchmark finished' "$log_file"; then
            echo "Benchmark command finished for $name"
            return 0
        fi
        sleep 1
    done

    echo "WARNING: benchmark command did not report completion after 120 seconds"
    return 0
}

close_fifo() {
    if [[ -n "${FIFO_OPENED-}" ]]; then
        exec 3>&-
        unset FIFO_OPENED
    fi
}

kill_background() {
    close_fifo
    if [[ -n "${CLIENT_PID-}" ]] && kill -0 "$CLIENT_PID" >/dev/null 2>&1; then
        echo "Stopping client PID $CLIENT_PID"
        kill -TERM "$CLIENT_PID" || true
        sleep 2
        kill -KILL "$CLIENT_PID" >/dev/null 2>&1 || true
        wait "$CLIENT_PID" 2>/dev/null || true
    fi
    if [[ -n "${SERVER_PID-}" ]] && kill -0 "$SERVER_PID" >/dev/null 2>&1; then
        echo "Stopping server PID $SERVER_PID"
        kill -TERM "$SERVER_PID" || true
        sleep 2
        kill -KILL "$SERVER_PID" >/dev/null 2>&1 || true
        wait "$SERVER_PID" 2>/dev/null || true
    fi
    if [[ -p "$FIFO_FILE" ]]; then
        rm -f "$FIFO_FILE"
    fi
}

profile_server() {
    local name="$1"
    echo "Profiling server PID $SERVER_PID for $RECORD_INTERVAL seconds"
    run_accelguide --mode collect --programName "$name" --pid "$SERVER_PID" --record-interval "$RECORD_INTERVAL" --data-dir "$TRACE_DIR"
}

run_case() {
    local name="$1"
    local server_path="$2"
    local ldpath="$3"
    local program_name="$4"
    shift 4
    local extra_args=("$@")

    start_server "$name" "$server_path" "$ldpath" "${extra_args[@]}"
    sleep 5
    start_client "$name"
    profile_server "$program_name" &
    local profiler_pid=$!
    sleep 2
    send_command "$BENCHMARK_CMD"
    wait_for_benchmark_finish "$name"
    echo "Waiting for profiler to complete..."
    wait "$profiler_pid"
    kill_background
    echo "Finished case $name"
    echo
    sleep 2
}

MEMCACHED_SERVER="$ROOT_DIR/memcached_grpc/memcached/memcached"
MICA_SERVER="$ROOT_DIR/mica_grpc/build/mica_server"
REDIS_SERVER="$ROOT_DIR/redis_grpc/redis-stable/src/redis-server"

if [[ ! -x "$MEMCACHED_SERVER" ]]; then
    echo "ERROR: memcached server binary not found at $MEMCACHED_SERVER"
    exit 1
fi
if [[ ! -x "$MICA_SERVER" ]]; then
    echo "ERROR: mica server binary not found at $MICA_SERVER"
    exit 1
fi
if [[ ! -x "$REDIS_SERVER" ]]; then
    echo "ERROR: redis server binary not found at $REDIS_SERVER"
    exit 1
fi

MEMCACHED_ARGS=()
if [[ $EUID -eq 0 ]]; then MEMCACHED_ARGS=(-u root); fi   # memcached refuses to run as root otherwise
run_case "memcached" "$MEMCACHED_SERVER" "$ROOT_DIR/memcached_grpc/build" "memcached" "${MEMCACHED_ARGS[@]}"
mkfifo "$FIFO_FILE"
run_case "mica" "$MICA_SERVER" "" "mica" "--threads" "$MICA_THREADS"
mkfifo "$FIFO_FILE"
run_case "redis" "$REDIS_SERVER" "$ROOT_DIR/redis_grpc/build" "redis"

echo "All profiling cases finished."
