# AccelGuide Apps

This directory contains four gRPC-related applications:

- `kvs_client_grpc`
- `memcached-grpc`
- `mica_grpc`
- `redis_grpc`

## Overview

`kvs_client_grpc` must be built first because it generates the protobuf/gRPC sources used by the other applications.

`mica_grpc` uses a hard-coded shared-memory path prefix in `mica/shm.c`; you must update that path before building the server.

`memcached-grpc` and `redis_grpc` both build shared libraries that must be visible at runtime via `LD_LIBRARY_PATH`.

## Prerequisites

- `cmake` (>= 3.10)
- `protobuf` and `gRPC` installed or available via CMake
- `Boost` development headers
- `autoconf` / `automake` (for memcached build)
- `libevent` and `zlib` development libraries
- A writable directory for `mica` shared-memory database files

## Build order

1. Build `kvs_client_grpc` first in a dedicated `build` subdirectory.
2. Build `memcached-grpc`.
3. Build `mica_grpc`.
4. Build `redis_grpc`.

### 1. Build `kvs_client_grpc`

This step generates the protobuf files and creates the `libkvs_grpc_proto.a` library used by the other apps.

```bash
cd /home/msrancic/AccelGuide/apps/kvs_client_grpc
mkdir -p build
cd build
cmake ..
make
```

### 2. Build `memcached-grpc`

```bash
cd /home/msrancic/AccelGuide/apps/memcached-grpc
mkdir -p build
cd build
cmake ..
make
```

### 3. Build `mica_grpc`

```bash
cd /home/msrancic/AccelGuide/apps/mica_grpc
mkdir -p build
cd build
cmake ..
make
```

### 4. Build `redis_grpc`

```bash
cd /home/msrancic/AccelGuide/apps/redis_grpc
mkdir -p build
cd build
cmake ..
make
```

## Important build notes

### `kvs_client_grpc` must be built first

The other apps depend on generated protobuf headers and the `libkvs_grpc_proto.a` library from `kvs_client_grpc/build`.

### Update `mica/shm.c`

Before running `mica_grpc`, edit `apps/mica_grpc/mica/shm.c` and change `mehcached_shm_path_prefix` on line 72 to point to a directory you create for database files.

Example:

```c
static const char *mehcached_shm_path_prefix = "/tmp/mehcached_shm_";
```

Then create that directory:

```bash
mkdir -p /tmp
```

The prefix must be writable and should exist before running the server.

### `LD_LIBRARY_PATH` for `memcached-grpc` and `redis_grpc`

Both `memcached-grpc` and `redis_grpc` build shared libraries that must be visible when their servers start.

For `memcached-grpc`:

```bash
cd /home/msrancic/AccelGuide/apps/memcached-grpc/build
LD_LIBRARY_PATH=$(pwd) ./memcached/memcached --threads=1 --memory-limit=2048
```

For `redis_grpc`:

```bash
cd /home/msrancic/AccelGuide/apps/redis_grpc/build
LD_LIBRARY_PATH=$(pwd) ./redis-stable/src/redis-server
```

If you use a different shell or path, replace `$(pwd)` with the absolute path to the build directory containing the generated `.so` file.

## Running the apps

### Run the client

After building `kvs_client_grpc`, the client binary is:

```bash
/home/msrancic/AccelGuide/apps/kvs_client_grpc/build/grpc_kvs_client
```

This will create a shell prompt that you can interact with to send load to one of the gRPC servers.

#### Commands

The shell accepts the following commands:

- `set <client_id> <key> <value>`
  - Sends a `set` request to the selected client thread.
  - `client_id` is zero-based and must be less than the number of threads passed to `grpc_kvs_client`.
  - `key` and `value` are whitespace-separated tokens; values containing spaces are not supported by the current shell parser.
  - Example: `set 0 mykey myvalue`

- `get <client_id> <key>`
  - Sends a `get` request to the selected client thread.
  - Example: `get 0 mykey`

- `benchmark <threads> <num_requests> <dataset_file> <dst_file> <set_get_fraction> <delay>`
  - Runs the benchmark helper with the specified options.
  - `threads` is the number of benchmark threads to use (must be <= provisioned client threads).
  - `num_requests` is the number of operations to issue.
  - `dataset_file` is the input dataset path.
  - `dst_file` is the destination file path used by the benchmark helper; currently it is read or generated internally.
  - `set_get_fraction` controls the mix of set/get operations.
  - `delay` is a per-request delay value used by the benchmark.
  - Example: `benchmark 1 1000000 /tmp/kvs_dataset.data /tmp/memcached_get.dst 20 1000`

The shell prints an error message for unsupported commands or invalid input formats.

### Server binaries

- `memcached-grpc`: built from `apps/memcached-grpc` as `memcached/memcached`
- `mica_grpc`: built from `apps/mica_grpc` as `dagger_mica_server`
- `redis_grpc`: built from `apps/redis_grpc` as `redis-stable/src/redis-server`

## Profiling with `profile_servers.sh`

The `profile_servers.sh` script starts a server, connects the gRPC client, and collects profiling data for a given workload. Results are saved to `AccelGuide/data`. To replicate profiling results:

1. Run `build_all.sh` to build the client and gRPC servers.
2. Run `profile_servers.sh`; this requires _root priveleges_ to launch perf.
3. Run `accelguide.py` via:
```bash
python3 accelguide.py --mode=analyse --programs redis mica memcached --batch
```

Note: this script runs accelguide as root to collect data, so the perf data files in the `AccelGuide/data` directory are owned by root. To resolve any permission issues, just run `chown -R <username> data`.

## Notes

- If you change the path prefix in `mica/shm.c`, rebuild `mica_grpc`.
- If `memcached-grpc` or `redis_grpc` fail to start with missing symbol/library errors, verify `LD_LIBRARY_PATH` includes the build directory where `dagger-memcached-grpc.so` or `dagger-redis-grpc.so` was produced.
