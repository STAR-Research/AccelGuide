#!/usr/bin/env bash
#
# run_all.sh -- one-click experiment workflow for the Scout (AccelGuide)
# artifact. Analyzes the provided LBR traces for Memcached, MICA, and Redis
# and produces the plots for Figs. 5, 7(a), 8, 9, and 10(b).
#
#   ./run_all.sh            Analyze the provided traces in data/ (default).
#   ./run_all.sh --collect  Customization: collect new traces on this
#                           machine (needs LBR) and analyze those instead.
#
# Each run writes its plots to results/run-<timestamp>/ (or --out DIR), so
# the reference plots in results/ are never overwritten. The provided
# traces in data/ are only read, never modified; traces collected with
# --collect are stored in the run directory.
#
# Run ./setup.sh first (./setup.sh --with-collection for --collect).

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROVIDED_DIR="$ROOT_DIR/data"
PROGRAMS=(redis mica memcached)
STAMP="$(date +%Y%m%d-%H%M%S)"

COLLECT=0
OUT_DIR=""
RECORD_INTERVAL="${RECORD_INTERVAL:-60}"

usage() {
    cat <<EOF
Usage: ./run_all.sh [options]

  --out DIR               Where to write plots (default: results/run-<timestamp>).

Customization (collect new traces instead of using the provided ones):
  --collect               Collect new traces on this machine, then analyze
                          them. Needs perf with LBR and ./setup.sh --with-collection.
  --record-interval S     Seconds of profiling per service (default: $RECORD_INTERVAL).
  --mica-threads N        MICA server threads (default: from
                          accelguide-env.sh, else 4).
  -h, --help              Show this help.
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --collect)         COLLECT=1; shift ;;
        --record-interval) RECORD_INTERVAL="$2"; shift 2 ;;
        --mica-threads)    MICA_THREADS_ARG="$2"; shift 2 ;;
        --out)             OUT_DIR="$2"; shift 2 ;;
        -h|--help)         usage; exit 0 ;;
        *) echo "Unknown option: $1" >&2; usage; exit 1 ;;
    esac
done

step() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
info() { printf '    %s\n' "$*"; }
die()  { printf '\n\033[31mERROR:\033[0m %s\n' "$*" >&2; exit 1; }

cd "$ROOT_DIR"
# Settings written by setup.sh (MICA_THREADS, MICA_SHM_DIR, CMAKE_PREFIX_PATH).
if [[ -f "$ROOT_DIR/accelguide-env.sh" ]]; then
    # shellcheck source=/dev/null
    source "$ROOT_DIR/accelguide-env.sh"
fi
export MICA_THREADS="${MICA_THREADS_ARG:-${MICA_THREADS:-4}}"
export MICA_SHM_DIR="${MICA_SHM_DIR:-/mnt/huge}"
export RECORD_INTERVAL
START=$SECONDS

have_traces() {   # have_traces DIR
    local p
    for p in "${PROGRAMS[@]}"; do
        [[ -s "$1/${p}_function.txt" ]] || return 1
    done
}

lbr_available() {
    local tmp ok=1
    perf --version >/dev/null 2>&1 || return 1
    tmp="$(mktemp /tmp/accelguide_lbr.XXXXXX)"
    perf record -q -j any_call,any_ret -e cycles -o "$tmp" -- sleep 0.2 >/dev/null 2>&1 || ok=0
    rm -f "$tmp"
    [[ $ok -eq 1 ]]
}

# ---------------------------------------------------------------- checks
step "Checking inputs"
if [[ $COLLECT -eq 0 ]]; then
    have_traces "$PROVIDED_DIR" || die "data/ is missing one or more provided traces:
       ${PROGRAMS[*]/%/_function.txt}
       Download them as described in the artifact appendix and place them in data/."
    info "using the provided traces in data/"
else
    lbr_available || die "--collect needs perf with LBR sampling, which is not available here.
       Collecting traces requires a bare-metal Intel machine and
       ./setup.sh --with-collection. Run ./run_all.sh without --collect
       to analyze the provided traces."
    need=$((2048 * MICA_THREADS))
    # Page files left by an earlier MICA run hold hugepages until MICA next
    # starts and deletes them, so delete them before counting free pages.
    rm -f "$MICA_SHM_DIR"/mehcached_shm_* 2>/dev/null || true
    free_pages=$(awk '/HugePages_Free/ {print $2}' /proc/meminfo)
    if ! mountpoint -q "$MICA_SHM_DIR" || (( free_pages < need )); then
        die "MICA needs $need free 2 MB hugepages and hugetlbfs at $MICA_SHM_DIR
       (found $free_pages free). Run ./setup.sh --with-collection --mica-threads $MICA_THREADS,
       or pass --mica-threads with a smaller value."
    fi
    info "collecting new traces (customization); the provided traces are not used"
fi

[[ -z "$OUT_DIR" ]] && OUT_DIR="$ROOT_DIR/results/run-$STAMP"
mkdir -p "$OUT_DIR"
OUT_DIR="$(cd "$OUT_DIR" && pwd)"
LOG_FILE="$OUT_DIR/run_all.log"
: >"$LOG_FILE"

# ---------------------------------------------------------------- collect
if [[ $COLLECT -eq 1 ]]; then
    TRACE_DIR="$OUT_DIR/traces"
    mkdir -p "$TRACE_DIR"
    step "Collecting traces (about $(( (RECORD_INTERVAL + 20) * 3 / 60 + 1 )) minutes)"
    info "MICA threads: $MICA_THREADS; profiling $RECORD_INTERVAL s per service"
    if ! TRACE_DIR="$TRACE_DIR" bash "$ROOT_DIR/apps/profile_servers.sh" >>"$LOG_FILE" 2>&1; then
        tail -n 20 "$LOG_FILE" >&2
        die "profiling failed; see $LOG_FILE and apps/logs/"
    fi
    # perf runs through sudo, so the collected traces are owned by root.
    if [[ -n "$(find "$TRACE_DIR" ! -user "$(id -u)" -print -quit)" ]]; then
        sudo chown -R "$(id -u):$(id -g)" "$TRACE_DIR"
    fi
    # The raw perf.data files are large and not needed for analysis.
    rm -f "$TRACE_DIR"/*_function.data
    have_traces "$TRACE_DIR" || die "profiling finished but some traces are missing or empty"
    for p in "${PROGRAMS[@]}"; do
        info "$p: $(wc -l <"$TRACE_DIR/${p}_function.txt") LBR records"
    done
else
    TRACE_DIR="$PROVIDED_DIR"
fi

# ---------------------------------------------------------------- analyze
step "Analyzing traces and plotting"
# accelguide.py writes plots to ./results/, so run it from the output
# directory to keep the reference plots in results/ intact.
mkdir -p "$OUT_DIR/results"
if ! (cd "$OUT_DIR" && python3 "$ROOT_DIR/accelguide.py" --mode analyse --batch \
        --programs "${PROGRAMS[@]}" --data-dir "$TRACE_DIR") >>"$LOG_FILE" 2>&1; then
    tail -n 20 "$LOG_FILE" >&2
    die "analysis failed; see $LOG_FILE"
fi
mv "$OUT_DIR"/results/*.png "$OUT_DIR"/
rmdir "$OUT_DIR/results"
# Figs. 9 and 10(b) in the paper's style, with the plotted values as CSV.
if ! python3 "$ROOT_DIR/paper_figures.py" --data-dir "$TRACE_DIR" --out "$OUT_DIR" \
        >>"$LOG_FILE" 2>&1; then
    tail -n 20 "$LOG_FILE" >&2
    die "plotting Figs. 9 and 10(b) failed; see $LOG_FILE"
fi

# ---------------------------------------------------------------- record
{
    echo "date:         $(date -Iseconds)"
    echo "host:         $(hostname)"
    echo "cpu:          $(awk -F': ' '/model name/ {print $2; exit}' /proc/cpuinfo)"
    echo "kernel:       $(uname -r)"
    if [[ $COLLECT -eq 1 ]]; then
        echo "traces:       collected in this run (traces/); ${RECORD_INTERVAL}s per service, MICA threads $MICA_THREADS"
    else
        echo "traces:       provided traces in data/"
    fi
    for p in "${PROGRAMS[@]}"; do
        echo "trace $p: $(wc -l <"$TRACE_DIR/${p}_function.txt") records, sha256 $(sha256sum "$TRACE_DIR/${p}_function.txt" | cut -c1-16)"
    done
} >"$OUT_DIR/run_info.txt"

# ---------------------------------------------------------------- summary
step "Done in $(( (SECONDS - START) / 60 )) min $(( (SECONDS - START) % 60 )) s"
missing=0
while IFS='|' read -r file figure; do
    if [[ -s "$OUT_DIR/$file" ]]; then
        printf '    %-24s %s\n' "$file" "$figure"
    else
        printf '    %-24s \033[31mMISSING\033[0m\n' "$file"; missing=1
    fi
done <<'EOF'
batch_tax_bars.png|Fig. 5
batch_chain_cdf.png|Fig. 7(a)
batch_tax_heatmap.png|Fig. 8
fig9_open_source.pdf|Fig. 9 (Memcached, MICA, Redis bars)
fig10b_mica.pdf|Fig. 10(b)
EOF
info ""
info "Plots and run details: ${OUT_DIR#"$ROOT_DIR"/}/"
info "Reference plots:       results/"
exit "$missing"
