# Collecting your own traces

The artifact's experiments analyze the LBR traces we provide in `data/`
(see `README.md`). This guide is for collecting **new** traces of
Memcached, MICA, and Redis on your own machine instead. It is optional
and not needed to reproduce the paper's results.

New traces will differ slightly from ours: LBR sampling is statistical,
and CPUs, compilers, and library versions differ. The trends in the
plots should hold, but exact percentages vary.

## Requirements

- **CPU:** an Intel CPU that exposes LBR to `perf` (Haswell or newer),
  on bare metal. Most cloud VMs do not expose LBR. AMD CPUs record only
  limited branch information and are not supported.
- **Memory:** MICA keeps its tables in 2 MB hugepages and reserves 4 GB
  of them per server thread. The default of 4 threads needs 16 GB of free
  memory; set `MICA_THREADS` (or `--mica-threads`) to fit your machine.
- **Software:** Linux with `perf`; CMake ≥ 3.10; gRPC and Protobuf with
  CMake package files; Boost (`iostreams`); `libevent`, `libhugetlbfs`,
  and `zlib` development packages; `autoconf`, `automake`, `libtool`.

Tested on Ubuntu 24.04 (GCC 13.3, CMake 3.28), with Ubuntu's gRPC 1.51
package and with gRPC v1.62.2 built from source. Run the setup as a
regular user with `sudo` rights, not as root.

## Quick start

```bash
./setup.sh --with-collection --check   # build services, hugepages, perf
./run_all.sh --collect                 # collect new traces, then plot
```

`run_all.sh --collect` profiles each service, stores the new traces in
`results/run-<timestamp>/traces/`, and plots them there. It never reads
or modifies the provided traces in `data/`. It stops before profiling if
LBR sampling is unavailable or MICA cannot get enough hugepages.
Profiling takes about 4 minutes.

Options for `run_all.sh --collect`:

| Option | Meaning |
|---|---|
| `--record-interval S` | Profile each service for `S` seconds (default 60). |
| `--mica-threads N` | MICA server threads (default: the value from `setup.sh`, else 4). |
| `--out DIR` | Write plots and traces to `DIR`. |

## What `setup.sh --with-collection` does

1. Installs the packages below with `apt`.
2. Uses the distribution's gRPC if it ships CMake package files;
   otherwise builds gRPC v1.62.2 from source into `deps/grpc` (30–90
   minutes, depending on core count) without installing it system-wide.
3. Builds the KVS client, Memcached, MICA, and Redis (`apps/build_all.sh`).
4. Reserves hugepages for MICA and mounts `hugetlbfs` at `/mnt/huge`.
5. Installs `perf`, sets `kernel.perf_event_paranoid=0`, and checks
   whether the CPU supports LBR sampling.
6. With `--check`, starts each server and sends it 2,000 requests. A
   successful check ends with:

   ```
   memcached: OK (2000 requests, 0 failed)
   redis: OK (2000 requests, 0 failed)
   mica: OK (2000 requests, 0 failed)
   ```

It writes `accelguide-env.sh` (MICA settings and, for a source-built
gRPC, the CMake search path); `source` it before rebuilding or profiling
by hand in a new shell. Other options: `--mica-threads N`,
`--grpc source` (always build gRPC from source), `--no-perf`,
`--no-hugepages`. Hugepage and `perf` settings last until reboot. Full
output goes to `setup.log`.

## Manual setup

**1. Packages** (Ubuntu 24.04; use the equivalents elsewhere):

```bash
sudo apt-get install build-essential cmake git autoconf automake libtool \
  pkg-config libevent-dev zlib1g-dev libhugetlbfs-dev libboost-iostreams-dev \
  libssl-dev python3-numpy python3-matplotlib python3-seaborn \
  libgrpc++-dev libprotobuf-dev protobuf-compiler protobuf-compiler-grpc \
  linux-tools-common linux-tools-$(uname -r)
```

If your distribution's gRPC has no `gRPCConfig.cmake`, build gRPC from
source. Position-independent code is required, because the Memcached and
Redis ports link gRPC into shared libraries:

```bash
git clone --depth 1 -b v1.62.2 --recurse-submodules --shallow-submodules \
  https://github.com/grpc/grpc
cmake -S grpc -B grpc/build -DgRPC_INSTALL=ON -DgRPC_BUILD_TESTS=OFF \
  -DCMAKE_POSITION_INDEPENDENT_CODE=ON -DCMAKE_INSTALL_PREFIX=$HOME/grpc
cmake --build grpc/build --target install
export CMAKE_PREFIX_PATH=$HOME/grpc
```

**2. Build.** The KVS client is built first because it generates the
Protobuf/gRPC sources the servers share:

```bash
cd apps && ./build_all.sh && cd ..
```

If the Redis build fails with `./configure: not found`, run `autoconf`
in `apps/redis_grpc/redis-stable/deps/jemalloc` and rebuild.

**3. Hugepages for MICA.** Reserve 2,048 2 MB pages per MICA thread
(8,192 for 4 threads) and mount `hugetlbfs`:

```bash
echo 8192 | sudo tee /proc/sys/vm/nr_hugepages
sudo mkdir -p /mnt/huge
sudo mount -t hugetlbfs -o uid=$(id -u),gid=$(id -g) nodev /mnt/huge
```

Set `MICA_SHM_DIR` to use another mount point, and `MICA_THREADS` for a
different thread count.

**4. perf.** Allow branch-stack sampling:

```bash
sudo sysctl -w kernel.perf_event_paranoid=0
```

## Collecting and analyzing by hand

```bash
source accelguide-env.sh          # if you used setup.sh
TRACE_DIR=$PWD/my_traces ./apps/profile_servers.sh
sudo chown -R $USER my_traces
python3 accelguide.py --mode analyse --batch \
  --programs redis mica memcached --data-dir my_traces
```

For each service in turn, `profile_servers.sh` starts the server and the
gRPC client and issues a benchmark of 10K requests (20% sets) over a
100K-pair dataset. Meanwhile it runs Scout's collector on the server's PID:

```bash
python3 accelguide.py --mode collect --pid <PID> --programName <name> \
  --record-interval 60 --data-dir <dir>
```

which runs `perf record -j any_call,any_ret` and converts the output with
`perf script -F brstacksym` to `<dir>/<name>_function.txt`.
**Without `TRACE_DIR`, the script writes to `data/` and replaces the
provided traces.** Note that `accelguide.py --mode analyse` without
`--data-dir` writes plots to `results/`, overwriting the reference plots.

## Collection settings

- **Workload:** edit `BENCHMARK_CMD` in `apps/profile_servers.sh`. Its
  arguments are threads, requests, dataset, output file, set/get
  fraction, and inter-request delay. Use
  `apps/kvs_client_grpc/gen_dataset.py` for larger datasets.
- **Profiling length:** `--record-interval` for `run_all.sh`, or
  `RECORD_INTERVAL` for `profile_servers.sh`. If a plot reports
  "No pattern_cycles to plot", the interval was too short.
- **Granularity:** `--granularity dbb` records all taken branches
  (dBB level) instead of only calls and returns.

## Profiling other applications

Profile any process with
`python3 accelguide.py --mode collect --pid <PID> --programName <name>`.
Run `--mode categorize --programName <name>` to list unlabeled functions
(written to `uncategorized`), and add them to the keyword files in
`bucketization/`. `--mode analyse --programName <name>` produces
per-program versions of all five plots.

## Troubleshooting

- **Every request fails with "failed to connect to all addresses":**
  gRPC routes even local Unix-socket connections through `http_proxy` /
  `https_proxy`. `profile_servers.sh` and `setup.sh --check` unset these;
  unset them yourself if you run the client by hand.
- **MICA aborts in `mehcached_shm_init`:** it could not allocate its
  hugepages. Check `HugePages_Free` in `/proc/meminfo` and that
  `MICA_SHM_DIR` is a `hugetlbfs` mount you can write to. Hugepage
  reservations do not survive a reboot.
- **Memcached or Redis fail with missing-library errors:** add their
  CMake build directories (containing `libmemcached-grpc.so` and
  `libdagger-redis-grpc.so`) to `LD_LIBRARY_PATH`.
- **Traces owned by root:** `profile_servers.sh` runs `perf` through
  `sudo`. `run_all.sh --collect` fixes ownership; after running
  `profile_servers.sh` by hand, `sudo chown -R $USER` the trace directory.
