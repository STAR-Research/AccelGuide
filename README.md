# AccelGuide

AccelGuide is the open-source implementation of the profiler from our
HPCA 2027 paper, *AccelGuide: Profiling to Guide Acceleration at Scale*. It
collects Intel LBR branch traces with Linux `perf`, labels each function with
a category (RPC, serialization, compression, memory, synchronization,
C libraries, kernel, or application logic), and plots where cycles go across
function sequences.

## Reproducing the paper's results

The experiments analyze LBR traces of Memcached, MICA, and Redis that we
provide, so no special hardware is needed.

1. Download [our traces](https://drive.google.com/drive/folders/1vF0PZPTsPYryq89RqGEemIZ9jF3nS55b?usp=sharing)
   into `data/`: `memcached_function.txt`, `mica_function.txt`, and
   `redis_function.txt`.
2. Install the Python dependencies (`numpy`, `matplotlib`, `seaborn`) and
   check that the traces are in place:
   ```bash
   ./setup.sh
   ```
3. Run all experiments:
   ```bash
   ./run_all.sh
   ```

`run_all.sh` writes these plots to `results/run-<timestamp>/`:

| Figure in paper | Analysis | Output file |
|---|---|---|
| Fig. 5 | Cycles spent in each function category | `batch_tax_bars.png` |
| Fig. 7(a) | CDF of cycles taken by each function sequence | `batch_chain_cdf.png` |
| Fig. 8 | Heatmap of calls between key function pairs | `batch_tax_heatmap.png` |
| Fig. 9 | Cycles in back-to-back network-function sequences | `batch_chain_pattern_cycles.png` |
| Fig. 10(b) | CDF of back-and-forth network-function executions | `fig10b_mica.png` |

Figs. 5, 7(a), and 8 show production services in the paper; these plots
apply the same analyses to Memcached, MICA, and Redis.
`batch_chain_pattern_cycles.png` reproduces the Memcached, MICA, and Redis
bars of Fig. 9, and `paper_figures.py` reproduces Fig. 10(b). The analysis is deterministic, so for the provided traces
these values match the reference outputs in `reference/`.

## Collecting your own traces

To profile Memcached, MICA, and Redis yourself (bare-metal Intel CPU with LBR
required):

```bash
./setup.sh --with-collection
./run_all.sh --collect
```

See [`COLLECTION.md`](COLLECTION.md) for requirements, options, and
troubleshooting.

## Profiling other applications

**Collect** a trace from a running process:

```bash
python3 accelguide.py --mode collect --pid <PID> --programName <NAME>
```

This records LBR call and return branches with `perf` and writes
`data/<NAME>_function.txt`. Options: `--record-interval S` (seconds,
default 10), `--granularity dbb` (all taken branches instead of calls and
returns), and `--data-dir DIR` (write somewhere other than `data/`).

**Categorize** functions. Each file in `bucketization/` (`rpc_keywords`,
`compress_keywords`, …) lists one keyword per line; `#` starts a comment. A
function gets the first category with a keyword that appears in its name;
functions matching no keyword count as application logic. To list them:

```bash
python3 accelguide.py --mode categorize --programName <NAME>
```

This prints a per-category summary and writes unmatched functions to
`uncategorized`, so you can add keywords for them.

**Analyze** one program, or several side by side:

```bash
python3 accelguide.py --mode analyse --programName <NAME>
python3 accelguide.py --mode analyse --batch --programs <NAME1> <NAME2> ...
```

Plots go to `results/` (prefixed with `<NAME>_` or `batch_`) and overwrite
files with the same name, including the reference plots. Use `--data-dir` to
read traces from another directory.

## Reading the plots

- **`*_tax_bars.png`:** share of `perf` samples in each category, based on
  the most recent function in each sample.
- **`*_chain_cdf.png`:** cumulative share of cycles across function
  sequences; a steep curve means a few sequences take most cycles.
- **`*_tax_heatmap.png`:** for each pair of categories, the average number of
  calls between them (color) and the number of sequences containing both
  (annotation).
- **`*_chain_pattern_cycles.png`:** share of cycles in each combination of
  RPC, serialization, compression, and synchronization functions that execute
  back-to-back.
- **`*_hops_cdf_pairs.png`:** for each pair of categories, how many times
  execution switches back and forth between them within a sequence.

## Troubleshooting

- **"No pattern_cycles to plot":** the recording was too short or the process
  was idle; collect again with a longer `--record-interval`.
- **`perf` permission errors:** run
  `sudo sysctl -w kernel.perf_event_paranoid=0`, or collect with `sudo`.

## License

AccelGuide is released under the MIT License (see [`LICENSE`](LICENSE)). The
bundled Memcached (BSD-3-Clause), MICA (Apache-2.0), and Redis 7.4.1
(RSALv2/SSPLv1) keep their original licenses.

## Citation

```latex
@inproceedings{rancic:hpca27:accelguide,
title={{AccelGuide: Profiling to Guide Acceleration at Scale}},
author={Rancic, Mihailo and Imran, Talha and Kolli, Aasheesh and Chang, Jichuan and Ranganathan, Parthasarathy and Sriraman, Akshitha},
booktitle={International Symposium on High-Performance Computer Architecture},
year={2027}}
```