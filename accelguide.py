# import symbolizer
# import perf_data_pb2
import collections
import seaborn as sns
import matplotlib.pyplot as plt
import functools
import cProfile
import pickle
import numpy as np
import re
import statistics
import subprocess
import argparse
import os

PERF_DATA_LOCATION = os.path.join(os.path.dirname(os.path.abspath(__file__)), "perf.data")
PERF_PROTO_LOCATION = os.path.join(os.path.dirname(os.path.abspath(__file__)), "perf.proto")

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BUCKETIZATION_DIR = os.path.join(SCRIPT_DIR, "bucketization")
UNCAT_FILE = os.path.join(SCRIPT_DIR, "uncategorized")
DATA_DIR = os.path.join(SCRIPT_DIR, "data")
RESULTS_DIR = os.path.join(SCRIPT_DIR, "results")

tax_categories = [
    "hash",
    "encryption",
    "mem",
    "serialization",
    "compress",
    "c_libraries",
    "rpc",
    "application_logic",
    "sync",
    "kernel",
]

# Global color map for consistent visualization
COLOR_MAP = {
    "mem": "#0037a7",
    "compress": "#a5a5a5",
    "serialization": "#D3FF3F",
    "encryption": "#B7B7B7",
    "rpc": "#FFE3AB",
    "sync": "#83B0DB",
    "synchronization": "#83B0DB",
    "c_libraries": "#FFD0E2",
    "kernel": "#595959",
    "application_logic": "#000000",
    "others": "#000000",
    "hash": "#000000",
    "miscellaneous": "#000000",
}

# Category name display mapping
CATEGORY_DISPLAY_MAP = {
    "mem": "Memory",
    "compress": "Compress",
    "serialization": "Serialization",
    "encryption": "Encryption",
    "rpc": "RPC",
    "sync": "Synchronization",
    "synchronization": "Synchronization",
    "c_libraries": "C Libraries",
    "kernel": "Kernel",
    "application_logic": "Application Logic",
    "others": "Others",
    "hash": "Hash",
    "miscellaneous": "Miscellaneous",
}

def display_name(category):
    return CATEGORY_DISPLAY_MAP.get(category, category.replace("_", " ").title())

# Paper style (same as paper_figures.py), used by batch_hops_cdf_pairs.png and
# batch_chain_pattern_cycles.png.
PROGRAM_DISPLAY_MAP = {"memcached": "Memcached", "mica": "MICA", "redis": "Redis"}
PAPER_CATEGORIES = [  # (category, legend label, color), stacking order as in Fig. 9
    ("rpc", "RPC", "#FFE3AB"),
    ("serialization", "Serialization", "#D3FF3F"),
    ("compress", "Compression", "#7F7F7F"),
    ("sync", "Synchronization", "#83B0DB"),
]
PAPER_GRID_COLOR = "#DDDDDD"
PAPER_PNG_DPI = 600


def program_display_name(program):
    return PROGRAM_DISPLAY_MAP.get(program, program)


def paper_style(font):
    """rc settings of the paper figures; use as `with paper_style(7): ...`."""
    return plt.rc_context({
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Helvetica", "Liberation Sans", "DejaVu Sans"],
        "font.size": font,
        "pdf.fonttype": 42, "ps.fonttype": 42,
    })


def paper_axes(ax, spines=("top", "right")):
    """Light grid, thin axes, no top/right spines, as in the paper figures."""
    for s in spines:
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_linewidth(0.6)
    ax.tick_params(length=2, width=0.6)
    ax.set_axisbelow(True)

plt.rcParams['figure.dpi'] = 300
plt.rcParams['savefig.dpi'] = 300

file_contents = {}

for tax in tax_categories:
    keyword_file = os.path.join(BUCKETIZATION_DIR, f"{tax}_keywords")
    with open(keyword_file, "r") as f:
        file_contents[tax] = f.readlines()

memo = {}

def bucketize(function_name):
    if function_name in memo:
        return memo[function_name]
    for tax in tax_categories:
        lines = file_contents[tax]
        for func in lines:
            func = func.split("#")[0].strip()
            if func in function_name:
                memo[function_name] = tax
                return tax
    with open(UNCAT_FILE, "a") as uncat:
        uncat.write(function_name + "\n")
    memo[function_name] = "application_logic"
    return "application_logic"

# 
top_functions_chains={} 


def plot_chain_cdf(perf_sample_events, program_name="default"):
    chain_cycles = []
    chain_total_cycles = 0
    for sample in perf_sample_events:
        curr_chain_cycles = 0
        for (branch, cycles) in sample:
            curr_chain_cycles += cycles
        chain_cycles.append(curr_chain_cycles)
        chain_total_cycles += curr_chain_cycles
    
    chain_percents = [(cycles/chain_total_cycles)*100 for cycles in chain_cycles]
    
    chain_percents.sort(reverse=True)

    cumulative = []
    for percent in chain_percents:
        if len(cumulative) == 0:
            cumulative.append(percent)
        else:
            cumulative.append(cumulative[-1]+percent)
    
    xs = [i/len(cumulative)*100 for i in range(len(cumulative))]
    ax = sns.lineplot(y=cumulative, x=xs)
    plt.xticks(size=14)
    plt.xlabel("Percent of Chains", fontsize=16)
    plt.ylabel("Percent of Cycles", fontsize=16)

    ax.set_xlim(left=0)
    ax.set_ylim(bottom=0)

    plt.savefig(f"results/{program_name}_chain_cdf.png", bbox_inches="tight")
    plt.cla()
    plt.clf()


def chain_combining(perf_sample_events, program_name="default"):
    bucketized_chains = []
    function_chains = []
    skippable=["c_libraries"]
    overall_cycles = 0
    for (i, sample) in enumerate(perf_sample_events):
        curr_chain = []
        curr_func_chain = []
        for (func, cycles) in sample:
            overall_cycles += cycles
            cat = None
            if func is None or func == "":
                cat = "UNKNOWN"
            else:
                cat = bucketize(func)
            curr_chain.append((cycles, cat))
            curr_func_chain.append((cycles, func))
        bucketized_chains.append(curr_chain)
        function_chains.append(curr_func_chain)
    
    accel_candidates = ["rpc", "serialization", "compress"]
    # get top functions
    func_cycles = {accel: {} for accel in accel_candidates}
    for chain, func_chain in zip(bucketized_chains, function_chains):
        for (cycles, cat), (_, func) in zip(chain, func_chain):
            if cat in accel_candidates:
                func_cycles[cat][func] = func_cycles[cat].get(func, 0) + cycles
    overall_top_funcs = []
    for accel in accel_candidates:
        sorted_top_funcs = sorted(list(func_cycles[accel].items()), key=(lambda x: x[1]), reverse=True)
        overall_top_funcs.extend(sorted_top_funcs[:20])
    only_funcs = [func for func, _ in overall_top_funcs]

    # split chains at app logic
    split_chains = []
    split_func_chains = []
    for chain, func_chain in zip(bucketized_chains, function_chains):
        split_chain = []
        split_func_chain = []
        for (cycles, cat), (_, func) in zip(chain, func_chain):
            split_chain.append((cycles, cat))
            split_func_chain.append((cycles, func))
            if cat == "application_logic":
                split_chains.append(split_chain)
                split_func_chains.append(split_func_chain)
                split_chain = []
                split_func_chain = []
        if len(split_chain) > 0:
            split_chains.append(split_chain)
            split_func_chains.append(split_func_chain)
    bucketized_chains = split_chains
    function_chains = split_func_chains
    # for chain in function_chains:
    #     func_str = "-->".join([str(tup) for tup in chain])
    #     print(f"[FUNC_STRS] {func_str}")
    joinable = {}
    for chain, func_chain in zip(bucketized_chains, function_chains):
        funcs = [func for _, func in func_chain]
        contains = [str(int(func in funcs)) for func in only_funcs]
        key = int("".join(contains), 2)

        if key == 0:
            continue
        joinable[key] = joinable.get(key, [])+[chain]
    seen_keys = []
    pattern_cycles = {}
    pattern_hops = {}
    for i, func in enumerate(overall_top_funcs):
        func_key = 1 << (len(overall_top_funcs) - i - 1)
        keys = [key for key in joinable.keys() if func_key & key]
        tax_cycles = [0 for _ in accel_candidates]
        curr_keyset_hops = []
        while keys:
            curr_key = keys.pop()
            if curr_key in seen_keys:
                continue
            seen_keys.append(curr_key)
            chains = joinable[curr_key]
            prev_cat = None
            hops = 0
            for chain in chains:
                for (cycles, cat) in chain:
                    if prev_cat and prev_cat != cat and cat not in skippable:
                        hops += 1
                    if cat in accel_candidates:
                        tax_cycles[accel_candidates.index(cat)] += cycles
                    prev_cat = cat
            new_keys = [key for key in joinable.keys() if key not in seen_keys and curr_key & key]
            keys.extend(new_keys)
            curr_keyset_hops.append(hops)
        contains_accel = [accel for i, accel in enumerate(accel_candidates) if tax_cycles[i]>0]
        rpc_id = "+".join(contains_accel)
        old = pattern_cycles.get(rpc_id, [0 for _ in accel_candidates])
        new = [old+curr for old, curr in zip(old, tax_cycles)]
        pattern_cycles[rpc_id] = new
        pattern_hops[rpc_id] = pattern_hops.get(rpc_id, []) + curr_keyset_hops
    line_str = "\t".join(["accel"] + accel_candidates)
    print(line_str)
    # Produce a horizontal stacked bar chart where each bar is a chain type (rpc_id)
    # and each stacked segment is the absolute cycles spent in that accel candidate.
    try:
        os.makedirs("results", exist_ok=True)
        keys = list(pattern_cycles.keys())
        if len(keys) == 0:
            print("No pattern_cycles to plot")
        else:
            # data_abs: rows=keys, cols=accel_candidates (absolute cycles)
            data_abs = np.array([pattern_cycles[k] for k in keys], dtype=float)
            # x-axis will show cycles (absolute). We'll also compute proportions for labels.
            total_cycles = float(overall_cycles) if overall_cycles > 0 else data_abs.sum()

            # use global color map
            color_map = COLOR_MAP

            def label_color_for_hex(hexcolor):
                # return 'black' for light colors, 'white' for dark colors
                h = hexcolor.lstrip('#')
                r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
                lum = 0.299 * r + 0.587 * g + 0.114 * b
                return 'black' if lum > 186 else 'white'

            y = np.arange(len(keys))
            fig, ax = plt.subplots(figsize=(8, max(4, len(keys)*0.25)))
            lefts = np.zeros(len(keys))
            for i, accel in enumerate(accel_candidates):
                vals = data_abs[:, i]
                col = color_map.get(accel, None)
                bars = ax.barh(y, vals, left=lefts, label=display_name(accel), color=col)
                # annotate each segment with proportion of overall cycles
                for j, (bar_val, bar) in enumerate(zip(vals, bars)):
                    if total_cycles <= 0 or bar_val <= 0:
                        continue
                    prop = bar_val / total_cycles
                    # skip tiny labels to avoid clutter
                    if prop < 0.01:
                        continue
                    cx = lefts[j] + bar_val / 2.0
                    cy = bar.get_y() + bar.get_height() / 2.0
                    lbl_color = label_color_for_hex(col) if col is not None else 'white'
                    ax.text(cx, cy, f"{prop:.1%}", ha='center', va='center', fontsize=8, color=lbl_color)
                lefts = lefts + vals

            keys_display = ["+".join(display_name(c) for c in k.split("+")) for k in keys]
            ax.set_yticks(y)
            ax.set_yticklabels(keys_display)
            ax.set_xlabel("Cycles", fontsize=12)
            ax.set_ylabel("Chain Type (rpc_id)", fontsize=12)
            ax.legend(title="Accel Type")
            plt.tight_layout()
            plt.savefig(f"results/{program_name}_chain_pattern_cycles.png", bbox_inches="tight")
            plt.cla()
            plt.clf()
            print(f"Saved stacked bar chart to results/{program_name}_chain_pattern_cycles.png")
    except Exception as e:
        print(f"Failed to create chain pattern plot: {e}")
    


def check_dependencies(func_chains, bucketized_chains, dependent_funcs):
    func_preds = {}
    dependent_cycles = 0
    dependent_chains = 0
    independent_cycles = 0
    independent_chains = 0
    for func_chain, bucket_chain in zip(func_chains, bucketized_chains):
        prev_func = None
        prev_bucket = None
        chain_cycles = 0
        count = 0
        for (cycles, func), (_, bucket) in zip(func_chain, bucket_chain):
            if (prev_func, func) in dependent_funcs:
                count += 1
            chain_cycles += cycles
            prev_func = func
        if count == 0:
            independent_cycles += chain_cycles
            independent_chains += 1
        else:
            dependent_cycles += chain_cycles
            dependent_chains += 1
    print(f"{independent_chains/(dependent_chains+independent_chains)}\t{independent_chains}\t{dependent_chains+independent_chains}")
    print(f"{independent_cycles/(dependent_cycles+independent_cycles)}\t{independent_cycles}\t{dependent_cycles+independent_cycles}")
 


def tax_heatmap(perf_sample_events, program_name="default", ip_to_func_name={}):
    tax_categories = [
    "c_libraries",
    "compress",
    "encryption",
    "mem",
    "sync",
    "rpc",
    "serialization",
    "application_logic",
    "kernel"
]
    bucketized_chains = []

    for (i, sample) in enumerate(perf_sample_events):
        taxes_found = []
        curr_chain = []
        for (func, cycles) in sample:
            if func is None or func == "":
                cat = "kernel"
            else:
                cat = bucketize(func)
            curr_chain.append(cat)
        bucketized_chains.append(curr_chain)
    

    heatmap_hops = np.full((len(tax_categories), len(tax_categories)), -1)
    heatmap_annotation = np.zeros((len(tax_categories), len(tax_categories)))
    
    for i, from_tax in enumerate(tax_categories):
        for j, to_tax in enumerate(tax_categories):
            if from_tax == to_tax:
                continue
            heat_val = 0
            heat_cycles = 0
            path_count = 0
            for chain in bucketized_chains:
                min_hops = 33
                found = False
                for (chain_idx, bucket) in enumerate(chain):
                    if bucket == from_tax:
                        to_chains = chain[chain_idx:]
                        for (search_idx, curr_bucket) in enumerate(to_chains):
                            if curr_bucket == to_tax:
                                found = True
                                min_hops = min(min_hops, np.abs(search_idx-chain_idx))
                heat_val += min_hops if found else 0
                path_count += 1 if found else 0
            heatmap_annotation[i, j] = path_count
            if path_count == 0: continue
            heatmap_hops[i, j] = heat_val/path_count
    tax_cats_display = [display_name(cat) for cat in tax_categories]
    ax =  sns.heatmap(heatmap_hops,
                xticklabels=tax_cats_display,
                yticklabels=tax_cats_display,
                annot=heatmap_annotation,
                fmt="g",
                linewidths=1,
                linecolor='black',
                vmax=20,
                annot_kws={"size": 7},
                cbar={"label": "# Function Calls Between"})
    
    plt.xticks(rotation=45, ha="right", rotation_mode="anchor")
    # plt.yticks(rotation=45, ha="right", rotation_mode="anchor")

    cbar= ax.collections[0].colorbar
    cbar.set_label("# Function Calls Between", size=9)


    plt.savefig(f"results/{program_name}_tax_heatmap.png", bbox_inches="tight")


# Minimum number of back-and-forth runs for a pair to appear in the hops CDF.
# The network-function pairs the figure is about use a lower minimum so they
# are shown even when they are less frequent in a given program.
HOPS_MIN_RUNS = 100
HOPS_PAIRS_OF_INTEREST = {"compress+rpc", "rpc+serialization", "rpc+sync"}
HOPS_MIN_RUNS_OF_INTEREST = 50


def hops_min_runs(pid):
    return HOPS_MIN_RUNS_OF_INTEREST if pid in HOPS_PAIRS_OF_INTEREST else HOPS_MIN_RUNS


def cdf_points(values):
    values = np.sort(np.asarray(values))
    if values.size == 0:
        return values, np.array([])
    unique_vals, counts = np.unique(values, return_counts=True)
    cumulative = np.cumsum(counts).astype(float) / values.size
    if unique_vals[0] != 0:
        unique_vals = np.concatenate(([0], unique_vals))
        cumulative = np.concatenate(([0.0], cumulative))
    return unique_vals, cumulative


def plot_hops_cdf(chains, program_name="default"):
    """Plot CDF of back-and-forth hops per chain.

    Input `chains` may be in several formats common in this file:
    - list of chains where each chain is a list of tuples like (cycles, func) or (func, cycles)
    - list of chains where each chain is a list of category strings
    The function normalizes to categories using `bucketize` when needed.
    """
    # Build per-pair hop counts. We'll extract two-category back-and-forth sequences
    # similar to logic used elsewhere in this file.
    from collections import defaultdict

    skippable = set(["mem", "hash", "c_libraries", "miscellaneous", "kernel"])
    hops_per_pair = defaultdict(list)

    for chain in chains:
        if not chain:
            continue
        # normalize to category sequence
        cats = []
        first = chain[0]
        if isinstance(first, tuple):
            for item in chain:
                a, b = item
                if isinstance(a, (int, float)):
                    maybe = b
                    cats.append(maybe if maybe in tax_categories else bucketize(maybe))
                else:
                    func = a
                    cats.append(bucketize(func))
        else:
            cats = list(chain)

        # Scan chain and extract subsequences that involve only two categories
        b2b_cats = []
        curr_hops = 0
        for c in cats:
            if c in skippable:
                # a skippable category ends the current pair: record it
                # before resetting, otherwise the run is silently dropped
                if len(b2b_cats) >= 2:
                    pid = "+".join(sorted(b2b_cats))
                    hops_per_pair[pid].append(curr_hops)
                b2b_cats = []
                curr_hops = 0
                continue
            if len(b2b_cats) < 2 and c not in b2b_cats:
                b2b_cats.append(c)
                curr_hops = max(0, len(b2b_cats) - 1)
            elif len(b2b_cats) == 0:
                b2b_cats = [c]
                curr_hops = 0
            elif b2b_cats[-1] == c:
                # repeated category, no new hop
                continue
            elif b2b_cats[0] == c:
                # toggled back to first category
                curr_hops += 1
                # rotate window to keep last two categories
                b2b_cats[0] = b2b_cats[1]
                b2b_cats[1] = c
            else:
                # encountered a 3rd category -> finalize previous pair if present
                if len(b2b_cats) >= 2:
                    pid = "+".join(sorted(b2b_cats))
                    hops_per_pair[pid].append(curr_hops)
                # start a new window with current category
                b2b_cats = [c]
                curr_hops = 0

        # at chain end, record any outstanding pair
        if len(b2b_cats) >= 2:
            pid = "+".join(sorted(b2b_cats))
            hops_per_pair[pid].append(curr_hops)

    if not hops_per_pair:
        print("No pairwise hops found to plot")
        return

    # Filter pairs: drop any pair that contains application logic and those with
    # too few instances (see hops_min_runs)
    filtered_pairs = []
    for pid, counts in hops_per_pair.items():
        parts = pid.split("+") if isinstance(pid, str) else []
        if "application_logic" in parts:
            continue
        if len(counts) < hops_min_runs(pid):
            continue
        # drop pairs where all observed hop counts are 1 or less
        if max(counts) <= 1:
            continue
        filtered_pairs.append((pid, counts))

    if not filtered_pairs:
        print("No pairs meet the filtering criteria (exclude application_logic, minimum run count)")
        return

    pairs_sorted = sorted(filtered_pairs, key=lambda kv: len(kv[1]), reverse=True)
    top_n = 10
    pairs_to_plot = pairs_sorted[:top_n]

    os.makedirs("results", exist_ok=True)
    fig, ax = plt.subplots(figsize=(8, 5))
    for pair_id, counts in pairs_to_plot:
        counts_arr = np.array(counts)
        xs, cumulative = cdf_points(counts_arr)
        ax.plot(xs, cumulative, label=f"{pair_id} (n={len(counts_arr)})")

    ax.set_xlabel("Number of Back-and-Forth Hops", fontsize=12)
    ax.set_ylabel("Cumulative Fraction of Chains", fontsize=12)
    ax.set_xlim(left=0)
    ax.set_ylim(bottom=0)
    ax.grid(True, linestyle='--', alpha=0.4)
    ax.legend(fontsize=8)
    plt.tight_layout()
    outpath = f"results/{program_name}_hops_cdf_pairs.png"
    plt.savefig(outpath, bbox_inches="tight")
    plt.cla()
    plt.clf()
    print(f"Saved per-pair hops CDF to {outpath}")

def tax_bars(perf_sample_events, program_name="default", ip_to_func_name={}):
    xs = tax_categories
    ys = [0 for _ in tax_categories]
    length = len(perf_sample_events)
    for (i, sample) in enumerate(perf_sample_events):
        if len(sample) == 0:
            length -= 1
            continue
        func = sample[0][0]  # Assuming the first element in the sample is the starting function
        if func is None or func == "":
            cat = "kernel"
        else:
            cat = bucketize(func)
        ys[xs.index(cat)] += 1
    ys = [y/length*100 for y in ys]

    # Add "others" category for remainder
    total_pct = sum(ys)
    if total_pct < 100:
        xs = list(xs) + ["others"]
        ys = ys + [100 - total_pct]

    os.makedirs("results", exist_ok=True)
    palette = [COLOR_MAP.get(cat, "#000000") for cat in xs]
    xs_display = [display_name(cat) for cat in xs]
    ax = sns.barplot(x=xs_display, y=ys, errorbar=None, palette=palette)
    plt.xticks(rotation=45, ha="right", rotation_mode="anchor")
    plt.xlabel("Tax Categories", fontsize=16)
    plt.ylabel("Percent of Samples", fontsize=16)
    plt.savefig(f"results/{program_name}_tax_bars.png", bbox_inches="tight")
    plt.cla()
    plt.clf()


def plot_chain_cdf_batch(programs_chains_dict):
    """Create subplots of chain CDF for multiple programs."""
    programs = sorted(programs_chains_dict.keys())
    n_progs = len(programs)
    fig, axes = plt.subplots(1, n_progs, figsize=(max(8, 4*n_progs), 5))
    if n_progs == 1:
        axes = [axes]
    
    for ax, prog in zip(axes, programs):
        chains = programs_chains_dict[prog]
        chain_cycles = []
        chain_total_cycles = 0
        for sample in chains:
            curr_chain_cycles = 0
            for (branch, cycles) in sample:
                curr_chain_cycles += cycles
            chain_cycles.append(curr_chain_cycles)
            chain_total_cycles += curr_chain_cycles
        
        if chain_total_cycles == 0:
            continue
        
        chain_percents = [(cycles/chain_total_cycles)*100 for cycles in chain_cycles]
        chain_percents.sort(reverse=True)
        cumulative = []
        for percent in chain_percents:
            cumulative.append(percent if not cumulative else cumulative[-1]+percent)
        
        xs = [i/len(cumulative)*100 for i in range(len(cumulative))]
        ax.plot(xs, cumulative, linewidth=2)
        ax.set_xlim(left=0)
        ax.set_ylim(bottom=0)
        ax.set_xlabel("Percent of Chains", fontsize=12)
        ax.set_ylabel("Percent of Cycles", fontsize=12)
        ax.set_title(prog, fontsize=14)
        ax.grid(True, alpha=0.3)
    
    plt.tight_layout()
    os.makedirs("results", exist_ok=True)
    plt.savefig("results/batch_chain_cdf.png", bbox_inches="tight")
    plt.cla()
    plt.clf()
    print("Saved batch chain CDF to results/batch_chain_cdf.png")


def plot_hops_cdf_batch(programs_chains_dict):
    """Create subplots of hops CDF for multiple programs."""
    from collections import defaultdict
    
    programs = sorted(programs_chains_dict.keys())
    panels = []  # (program, [(pair, counts), ...]) in plotting order

    skippable = set(["mem", "hash", "c_libraries", "miscellaneous", "kernel"])
    
    for prog in programs:
        chains = programs_chains_dict[prog]
        hops_per_pair = defaultdict(list)
        
        for chain in chains:
            if not chain:
                continue
            cats = []
            first = chain[0]
            if isinstance(first, tuple):
                for item in chain:
                    a, b = item
                    if isinstance(a, (int, float)):
                        maybe = b
                        cats.append(maybe if maybe in tax_categories else bucketize(maybe))
                    else:
                        func = a
                        cats.append(bucketize(func))
            else:
                cats = list(chain)
            
            b2b_cats = []
            curr_hops = 0
            for c in cats:
                if c in skippable:
                    # a skippable category ends the current pair: record it
                    # before resetting, otherwise the run is silently dropped
                    if len(b2b_cats) >= 2:
                        pid = "+".join(sorted(b2b_cats))
                        hops_per_pair[pid].append(curr_hops)
                    b2b_cats = []
                    curr_hops = 0
                    continue
                if len(b2b_cats) < 2 and c not in b2b_cats:
                    b2b_cats.append(c)
                    curr_hops = max(0, len(b2b_cats) - 1)
                elif len(b2b_cats) == 0:
                    b2b_cats = [c]
                    curr_hops = 0
                elif b2b_cats[-1] == c:
                    continue
                elif b2b_cats[0] == c:
                    curr_hops += 1
                    b2b_cats[0] = b2b_cats[1]
                    b2b_cats[1] = c
                else:
                    if len(b2b_cats) >= 2:
                        pid = "+".join(sorted(b2b_cats))
                        hops_per_pair[pid].append(curr_hops)
                    b2b_cats = [c]
                    curr_hops = 0
            
            if len(b2b_cats) >= 2:
                pid = "+".join(sorted(b2b_cats))
                hops_per_pair[pid].append(curr_hops)
        
        filtered_pairs = []
        for pid, counts in hops_per_pair.items():
            parts = pid.split("+")
            if "application_logic" in parts:
                continue
            if len(counts) < hops_min_runs(pid):
                continue
            if max(counts) <= 1:
                continue
            filtered_pairs.append((pid, counts))

        pairs_sorted = sorted(filtered_pairs, key=lambda kv: len(kv[1]), reverse=True)
        panels.append((prog, pairs_sorted[:10]))

    with paper_style(7):
        _plot_hops_cdf_panels(panels)
    print("Saved batch hops CDF to results/batch_hops_cdf_pairs.png")


# Fig. 10(b) style for the hops CDF: (legend label, color) per pair
HOPS_PAIR_STYLE = {
    "compress+rpc": (("Compression", "RPC"), "#B4A7E5"),
    "rpc+serialization": (("Serialization", "RPC"), "#FF00FF"),
    "rpc+sync": (("RPC", "Synchronization"), "#48BBC4"),
}
HOPS_OTHER_COLORS = ["#E69F00", "#009E73", "#D55E00", "#0072B2", "#CC79A7", "#999999"]


def _hops_legend_entry(color, left, right, font):
    """Legend line + 'left <-> right', as in paper_figures.py."""
    from matplotlib.lines import Line2D
    from matplotlib.offsetbox import DrawingArea, HPacker, TextArea
    from matplotlib.patches import FancyArrowPatch
    cap = 0.72 * font
    line = DrawingArea(11, cap, 0, 0)
    line.add_artist(Line2D([0, 11], [cap / 2, cap / 2], color=color, lw=2.4,
                           solid_capstyle="butt"))
    arrow = DrawingArea(7, cap, 0, 0)
    arrow.add_artist(FancyArrowPatch((0.3, cap / 2), (6.7, cap / 2),
                                     arrowstyle="<|-|>,head_length=1.5,head_width=0.75",
                                     lw=0.45, color="black", shrinkA=0, shrinkB=0))
    return HPacker(children=[line, TextArea(left), arrow, TextArea(right)],
                   align="baseline", pad=0, sep=1.2)


def _plot_hops_cdf_panels(panels, font=7):
    """One Fig. 10(b)-style panel per program, with a shared legend on top."""
    from matplotlib.offsetbox import AnchoredOffsetbox, HPacker

    # Style per pair: the paper's for the network-function pairs, others in order
    pair_ids = [p for p in HOPS_PAIR_STYLE if any(p == q for _, ps in panels for q, _ in ps)]
    pair_ids += sorted({q for _, ps in panels for q, _ in ps} - set(pair_ids))
    styles, k = {}, 0
    for pid in pair_ids:
        if pid in HOPS_PAIR_STYLE:
            styles[pid] = HOPS_PAIR_STYLE[pid]
        else:
            a, b = pid.split("+")
            styles[pid] = ((display_name(a), display_name(b)), HOPS_OTHER_COLORS[k % len(HOPS_OTHER_COLORS)])
            k += 1

    longest = max((max(c) for _, ps in panels for _, c in ps), default=0)
    xmax = max(15, 5 * int(np.ceil(longest / 5)))
    n = max(1, len(panels))
    fig, axes = plt.subplots(1, n, figsize=(1.75 * n + 0.35, 2.0), squeeze=False)
    axes = axes[0]
    for i, (ax, (prog, pairs)) in enumerate(zip(axes, panels)):
        for pid, counts in pairs:
            # CDF at every hop count, flat to the right edge, as in Fig. 10(b)
            arr = np.asarray(counts, dtype=int)
            ys = list(100.0 * np.cumsum(np.bincount(arr)) / arr.size)
            ys += [ys[-1]] * (xmax + 1 - len(ys))
            ax.plot(np.arange(len(ys)), ys, color=styles[pid][1], lw=1.6,
                    solid_capstyle="round", clip_on=False)
        ax.set_xlim(0, xmax)
        ax.set_ylim(0, 100)
        ax.set_xticks(list(range(0, xmax + 1, 5)))
        ax.set_yticks([0, 25, 50, 75, 100])
        ax.set_yticklabels([f"{v}%" for v in (0, 25, 50, 75, 100)] if i == 0 else [])
        if i == 0:
            ax.set_ylabel("CDF")
        ax.set_xlabel("Back-and-forth executions")
        ax.set_title(program_display_name(prog), fontsize=font)
        ax.grid(color=PAPER_GRID_COLOR, lw=0.5)
        paper_axes(ax)

    entries = [_hops_legend_entry(styles[p][1], *styles[p][0], font) for p in pair_ids]
    fig.tight_layout(rect=(0, 0, 1, 0.93), w_pad=0.8)
    if entries:
        fig.add_artist(AnchoredOffsetbox(
            loc="upper center", frameon=False, pad=0.2, borderpad=0,
            child=HPacker(children=entries, align="top", pad=0, sep=10),
            bbox_to_anchor=(0.5, 1.0), bbox_transform=fig.transFigure))
    os.makedirs("results", exist_ok=True)
    fig.savefig("results/batch_hops_cdf_pairs.png", dpi=PAPER_PNG_DPI)
    plt.close(fig)


def tax_heatmap_batch(programs_chains_dict):
    """Create subplots of tax heatmap for multiple programs."""
    programs = sorted(programs_chains_dict.keys())
    n_progs = len(programs)
    fig, axes = plt.subplots(1, n_progs, figsize=(max(8, 6*n_progs), 6), layout='constrained')
    if n_progs == 1:
        axes = [axes]
    
    tax_cats = [
        "c_libraries", "compress", "hash", "encryption", "mem", "sync", "rpc",
        "serialization", "kernel"
    ]
    
    for ax, prog in zip(axes, programs):
        chains = programs_chains_dict[prog]
        bucketized_chains = []
        for sample in chains:
            curr_chain = []
            for (func, cycles) in sample:
                if func is None or func == "":
                    cat = "kernel"
                else:
                    cat = bucketize(func)
                curr_chain.append(cat)
            bucketized_chains.append(curr_chain)
        
        heatmap_hops = np.full((len(tax_cats), len(tax_cats)), -1)
        heatmap_annotation = np.zeros((len(tax_cats), len(tax_cats)))
        
        for i, from_tax in enumerate(tax_cats):
            for j, to_tax in enumerate(tax_cats):
                if from_tax == to_tax:
                    continue
                heat_val = 0
                path_count = 0
                for chain in bucketized_chains:
                    min_hops = 33
                    found = False
                    for (chain_idx, bucket) in enumerate(chain):
                        if bucket == from_tax:
                            to_chains = chain[chain_idx:]
                            for (search_idx, curr_bucket) in enumerate(to_chains):
                                if curr_bucket == to_tax:
                                    found = True
                                    min_hops = min(min_hops, np.abs(search_idx-chain_idx))
                    heat_val += min_hops if found else 0
                    path_count += 1 if found else 0
                heatmap_annotation[i, j] = path_count
                if path_count > 0:
                    heatmap_hops[i, j] = heat_val/path_count

        tax_cats_display = [display_name(cat) for cat in tax_cats]
        sns.heatmap(heatmap_hops, xticklabels=tax_cats_display, yticklabels=tax_cats_display,
                    annot=heatmap_annotation, fmt="g", linewidths=1, linecolor='black',
                    vmax=20, annot_kws={"size": 7}, ax=ax, cbar=False)
        ax.set_title(prog, fontsize=14)
    
    # Add a shared colorbar for the batch figure.
    if n_progs > 0:
        first_heatmap = axes[0].collections[0]
        fig.colorbar(first_heatmap, ax=axes, orientation='vertical', fraction=0.05, pad=0.04, label='Average hops')

    # plt.constrained_layout()
    os.makedirs("results", exist_ok=True)
    plt.savefig("results/batch_tax_heatmap.png", bbox_inches="tight")
    plt.cla()
    plt.clf()
    print("Saved batch tax heatmap to results/batch_tax_heatmap.png")


def tax_bars_batch(programs_chains_dict):
    """Create horizontal stacked bar chart for tax bars across programs."""
    programs = sorted(programs_chains_dict.keys())
    
    # Collect tax category starting points per program
    tax_cats = [
        "c_libraries", "compress", "hash", "encryption", "mem", "sync", "rpc",
        "serialization", "kernel"
    ]
    
    data = {}
    for prog in programs:
        chains = programs_chains_dict[prog]
        ys = [0 for _ in tax_cats]
        length = len(chains)
        for sample in chains:
            if len(sample) == 0:
                length -= 1
                continue
            func = sample[0][0]
            if func is None or func == "":
                cat = "kernel"
            else:
                cat = bucketize(func)
            if cat in tax_cats:
                ys[tax_cats.index(cat)] += 1
        ys = [y/length*100 if length > 0 else 0 for y in ys]

        # Add "others" category for remainder
        total_pct = sum(ys)
        if total_pct < 100:
            ys.append(100 - total_pct)

        data[prog] = ys
    
    # Create horizontal stacked bar
    y_pos = np.arange(len(programs))
    fig, ax = plt.subplots(figsize=(10, max(5, len(programs)*0.5)))

    left = np.zeros(len(programs))

    # Add "others" to the category list
    all_cats = list(tax_cats) + ["others"]

    def label_color_for_hex(hexcolor):
        h = hexcolor.lstrip('#')
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        lum = 0.299 * r + 0.587 * g + 0.114 * b
        return 'black' if lum > 186 else 'white'

    for idx, cat in enumerate(all_cats):
        vals = np.array([data[prog][idx] for prog in programs])
        color = COLOR_MAP.get(cat, "#000000")
        bars = ax.barh(y_pos, vals, left=left, label=display_name(cat), color=color)
        
        # Add percentage labels to segments >= 1%
        for i, (bar_val, bar) in enumerate(zip(vals, bars)):
            if bar_val >= 1.0:
                x_pos = left[i] + bar_val / 2
                y_pos_bar = bar.get_y() + bar.get_height() / 2
                lbl_color = label_color_for_hex(color) if color else 'white'
                ax.text(x_pos, y_pos_bar, f'{bar_val:.1f}%', ha='center', va='center', fontsize=8, color=lbl_color, fontweight='bold')
        
        left += vals

    ax.set_yticks(y_pos)
    ax.set_yticklabels(programs)
    ax.set_xlabel("Percent of Samples", fontsize=12)
    ax.set_ylabel("Program", fontsize=12)
    ax.legend(title="Tax Categories", bbox_to_anchor=(1.05, 1), loc='upper left', fontsize=8)
    plt.tight_layout()

    os.makedirs("results", exist_ok=True)
    plt.savefig("results/batch_tax_bars.png", bbox_inches="tight")
    plt.cla()
    plt.clf()
    print("Saved batch tax bars to results/batch_tax_bars.png")


def chain_combining_batch(programs_chains_dict):
    """Batch chain combining: single plot with program labels on each bar."""
    accel_candidates = ["rpc", "serialization", "compress", "sync"]
    skippable = set(["mem", "hash", "c_libraries", "miscellaneous"])
    
    all_pattern_cycles = {}  # (program, rpc_id) -> cycles
    overall_cycles_per_prog = {}
    
    for program, chains in programs_chains_dict.items():
        overall_cycles = 0
        bucketized_chains = []
        function_chains = []
        
        for sample in chains:
            curr_chain = []
            curr_func_chain = []
            for (func, cycles) in sample:
                overall_cycles += cycles
                if func is None or func == "":
                    cat = "UNKNOWN"
                else:
                    cat = bucketize(func)
                curr_chain.append((cycles, cat))
                curr_func_chain.append((cycles, func))
            bucketized_chains.append(curr_chain)
            function_chains.append(curr_func_chain)
        
        # Get top functions
        func_cycles = {accel: {} for accel in accel_candidates}
        for chain, func_chain in zip(bucketized_chains, function_chains):
            for (cycles, cat), (_, func) in zip(chain, func_chain):
                if cat in accel_candidates:
                    func_cycles[cat][func] = func_cycles[cat].get(func, 0) + cycles
        
        overall_top_funcs = []
        for accel in accel_candidates:
            sorted_top_funcs = sorted(list(func_cycles[accel].items()), key=lambda x: x[1], reverse=True)
            overall_top_funcs.extend(sorted_top_funcs[:20])
        only_funcs = [func for func, _ in overall_top_funcs]
        
        # Split chains at app logic
        split_chains = []
        split_func_chains = []
        for chain, func_chain in zip(bucketized_chains, function_chains):
            split_chain = []
            split_func_chain = []
            for (cycles, cat), (_, func) in zip(chain, func_chain):
                split_chain.append((cycles, cat))
                split_func_chain.append((cycles, func))
                if cat == "application_logic":
                    split_chains.append(split_chain)
                    split_func_chains.append(split_func_chain)
                    split_chain = []
                    split_func_chain = []
            if split_chain:
                split_chains.append(split_chain)
                split_func_chains.append(split_func_chain)
        
        # Build pattern cycles
        joinable = {}
        for chain, func_chain in zip(split_chains, split_func_chains):
            funcs = [func for _, func in func_chain]
            contains = [str(int(func in funcs)) for func in only_funcs]
            key = int("".join(contains), 2) if contains else 0
            if key > 0:
                joinable[key] = joinable.get(key, []) + [chain]
        
        pattern_cycles = {}
        seen_keys = []
        for i, func in enumerate(overall_top_funcs):
            func_key = 1 << (len(overall_top_funcs) - i - 1)
            keys = [key for key in joinable.keys() if func_key & key]
            tax_cycles = [0 for _ in accel_candidates]
            while keys:
                curr_key = keys.pop()
                if curr_key in seen_keys:
                    continue
                seen_keys.append(curr_key)
                chains_for_key = joinable[curr_key]
                prev_cat = None
                for chain in chains_for_key:
                    for (cycles, cat) in chain:
                        if cat in accel_candidates:
                            tax_cycles[accel_candidates.index(cat)] += cycles
                        prev_cat = cat
                new_keys = [key for key in joinable.keys() if key not in seen_keys and curr_key & key]
                keys.extend(new_keys)
            
            contains_accel = [accel for i, accel in enumerate(accel_candidates) if tax_cycles[i] > 0]
            rpc_id = "+".join(contains_accel) if contains_accel else "none"
            old = pattern_cycles.get(rpc_id, [0 for _ in accel_candidates])
            pattern_cycles[rpc_id] = [old[j] + tax_cycles[j] for j in range(len(accel_candidates))]
        
        for rpc_id, cycles in pattern_cycles.items():
            key = (program, rpc_id)
            all_pattern_cycles[key] = cycles
        overall_cycles_per_prog[program] = overall_cycles
    
    # Plot combined data
    programs = sorted(programs_chains_dict.keys())
    all_rpc_ids = sorted(set(rpc_id for (prog, rpc_id) in all_pattern_cycles.keys()))

    # Filter out "none" chains
    all_rpc_ids = [rpc_id for rpc_id in all_rpc_ids if rpc_id and rpc_id != "none"]

    # Calculate total cycles for filtering and percentage normalization
    total_cycles = 0
    for cycles_list in all_pattern_cycles.values():
        total_cycles += sum(cycles_list)

    # Filter out chains that consume <0.5% of total cycles
    filtered_rpc_ids = []
    for rpc_id in all_rpc_ids:
        rpc_total = 0
        for prog in programs:
            key = (prog, rpc_id)
            cycles = all_pattern_cycles.get(key, [0, 0, 0])
            overall_cycles = overall_cycles_per_prog.get(prog, 0)
            if overall_cycles > 0 and sum(cycles) / overall_cycles >= 0.005:
                filtered_rpc_ids.append(rpc_id)
                break
    all_rpc_ids = filtered_rpc_ids

    # Bars to draw: every chain type with cycles in that program
    prog_active_rpc_ids = {}
    for prog in programs:
        prog_active_rpc_ids[prog] = [
            rpc_id for rpc_id in all_rpc_ids
            if any(c > 0 for c in all_pattern_cycles.get((prog, rpc_id), [0]))]

    # Percent of the program's cycles per category, largest bars first
    groups = []
    for prog in programs:
        overall_cycles = overall_cycles_per_prog.get(prog, 0)
        bars = []
        for rpc_id in prog_active_rpc_ids[prog]:
            cycles = all_pattern_cycles[(prog, rpc_id)]
            pcts = {accel: (100.0 * cycles[i] / overall_cycles if overall_cycles else cycles[i])
                    for i, accel in enumerate(accel_candidates) if cycles[i] > 0}
            bars.append(pcts)
        if bars:
            groups.append((program_display_name(prog), sorted(bars, key=lambda b: -sum(b.values()))))

    with paper_style(6.5):
        _plot_chain_pattern_cycles(groups)
    print("Saved batch chain combining to results/batch_chain_pattern_cycles.png")


def _plot_chain_pattern_cycles(groups):
    """Fig. 9 style (as in paper_figures.py): one stacked bar per chain type."""
    font, row, width = 6.5, 0.065, 3.4      # font size, inches per bar, figure width
    left_m, right_m, gap_bars = 0.22, 0.98, 0.35   # narrower left margin than Fig. 9: short names
    # Gaps only where a one-bar program's label would touch a divider line
    rows, spans, gaps, y = [], [], [], 0.0
    for i, (name, bars) in enumerate(groups):
        gap = 0.0
        if i:
            gap = gap_bars * ((len(bars) == 1) + (len(groups[i - 1][1]) == 1)) / 2
        y += gap
        gaps.append(gap)
        start = y
        for bar in bars:
            rows.append((y, bar))
            y += 1
        spans.append((name, start, y))
    longest = max((sum(b.values()) for _, b in rows), default=0)
    xmax = max(30, 10 * int(np.ceil(longest / 10)))
    height = row * y + 0.55
    fig, ax = plt.subplots(figsize=(width, height))

    for yy, bar in rows:
        left = 0.0
        for key, _, color in PAPER_CATEGORIES:
            v = bar.get(key, 0)
            if v <= 0:
                continue
            ax.barh(yy, v, left=left, height=1.0, color=color, edgecolor="none", zorder=2)
            if v >= 0.9 and round(v) >= 1:
                ax.text(left + v / 2, yy, f"{v:.0f}", ha="center", va="center", fontsize=font - 0.5,
                        color="white" if color == "#7F7F7F" else "black", zorder=3)
            left += v

    reach = xmax * left_m / (right_m - left_m)  # from x = 0 to the figure's left edge
    for i, (name, a, b) in enumerate(spans):
        ax.text(-0.02 * xmax, (a + b - 1) / 2, name, ha="right", va="center")
        if i:
            sep = a - gaps[i] / 2 - 0.5
            ax.plot([-reach, xmax], [sep, sep], color="#BBBBBB", lw=0.5, clip_on=False, zorder=1)

    ax.set_ylim(y - 0.5, -0.6)
    ax.set_xlim(0, xmax)
    ax.set_xticks(list(range(0, xmax + 1, 10)))
    ax.set_yticks([])
    ax.set_xlabel("% Cycles")
    ax.grid(axis="x", color=PAPER_GRID_COLOR, lw=0.5, zorder=0)
    paper_axes(ax, spines=("top", "right", "left"))
    ax.axvline(0, color="black", lw=0.6, zorder=3)

    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for _, _, c in PAPER_CATEGORIES]
    fig.legend(handles, [l for _, l, _ in PAPER_CATEGORIES], loc="upper center", ncol=len(handles),
               frameon=False, handlelength=0.8, handletextpad=0.3, columnspacing=0.8,
               bbox_to_anchor=(0.5, 1.0))
    fig.subplots_adjust(left=left_m, right=right_m, top=1 - 0.2 / height, bottom=0.31 / height)
    os.makedirs("results", exist_ok=True)
    fig.savefig("results/batch_chain_pattern_cycles.png", dpi=PAPER_PNG_DPI)
    plt.close(fig)
    
def parse_script_file(path):
    chains = []
    branches = []
    with open(path, "r") as f:
        lines = f.readlines()
        for i, line in enumerate(lines):
            line = line.strip()
            chain = []
            funcs = re.split(r"(\d+ )", line)

            for j in range(0, len(funcs), 2):
                func = funcs[j]
                if j < len(funcs)-1:
                  func = funcs[j] + funcs[j+1]
                elems = func.split("/")
                func_name = "".join(elems[0].split("+")[:-1])
                to_func_name = "".join(elems[1].split("+")[:-1])
                cycles = int(elems[-1])
                chain.insert(0, (func_name, cycles))
                branches.append((func_name, to_func_name, cycles))
            chains.append(chain)
    return chains

def last_paren_index(str):
    count = 0
    candidate = -1
    for i, char in enumerate(str):
        if char == "(":
            if count == 0:
                candidate = i
            count += 1
        if char == ")":
            count -= 1
    return candidate

        
def collect(pid, record_interval, program_name, granularity="function"):
    #sudo perf record -j any_call,any_ret
    os.makedirs(DATA_DIR, exist_ok=True)
    branch_filter_select = {"function": "any_call,any_ret",
                            "dbb": "any"}
    branch_filter = branch_filter_select[granularity]
    output_file = os.path.join(DATA_DIR, f"{program_name}_{granularity}.data")
    exec_arr = ["perf", "record",
                "-j", branch_filter,
                "-p", str(pid),
                "-o", output_file,
                "--", "sleep", str(record_interval)]
    subprocess.run(exec_arr)


def convert(program_name, granularity="function"):
    input_file = os.path.join(DATA_DIR, f"{program_name}_{granularity}.data")
    output_file = os.path.join(DATA_DIR, f"{program_name}_{granularity}.txt")
    exec_arr = ["perf", "script",
                "-i", input_file,
                "-F", "brstacksym"]
    with open(output_file, "w") as f:
        subprocess.run(exec_arr, stdout=f)


def categorize_chains(program_name, granularity="function"):
    """Categorize all functions in chains and print results."""
    script_file = os.path.join(DATA_DIR, f"{program_name}_{granularity}.txt")
    if not os.path.exists(script_file):
        script_file = os.path.join(SCRIPT_DIR, "redis_call_only.txt")  # Fallback for backwards compatibility

    print(f"Loading chains from {script_file}")
    chains = parse_script_file(script_file)

    # Collect all unique functions and their categories
    function_categories = {}
    for chain in chains:
        for func, cycles in chain:
            if func not in function_categories:
                cat = bucketize(func)
                function_categories[func] = cat

    # Sort by category then by function name
    sorted_funcs = sorted(function_categories.items(), key=lambda x: (x[1], x[0]))

    # Print results grouped by category
    print("\n" + "="*80)
    print(f"Function Categorization Report ({len(function_categories)} unique functions)")
    print("="*80 + "\n")

    current_cat = None
    cat_count = {}
    for func, cat in sorted_funcs:
        if cat != current_cat:
            if current_cat is not None:
                print()
            current_cat = cat
            cat_count[cat] = cat_count.get(cat, 0) + 1
            print(f"\n[{display_name(cat).upper()}]")

        print(f"  {func}")

    print("\n" + "="*80)
    print("Summary by Category:")
    print("="*80)
    for cat in sorted(cat_count.keys()):
        count = sum(1 for f, c in sorted_funcs if c == cat)
        print(f"  {display_name(cat):<20} {count:>5} functions")

    print("="*80)


def work(program_name, analyses, granularity="function"):
    script_file = os.path.join(DATA_DIR, f"{program_name}_{granularity}.txt")
    if not os.path.exists(script_file):
        script_file = os.path.join(SCRIPT_DIR, "redis_call_only.txt")  # Fallback for backwards compatibility
    
    print("Generating chain cycle distribution")
    chains = parse_script_file(script_file)
    plot_chain_cdf(chains, program_name)
    print("Generating hops CDF")
    plot_hops_cdf(chains, program_name)
    print("Combining chains by common functions")
    chain_combining(chains, program_name)
    print("Generating Tax Breakdown")
    tax_bars(chains, program_name)
    print("Generating heatmap")
    tax_heatmap(chains, program_name)


def batch_work(program_names, analyses, granularity="function"):
    """Run analysis on multiple programs with batch plots."""
    programs_chains_dict = {}

    for prog_name in program_names:
        script_file = os.path.join(DATA_DIR, f"{prog_name}_{granularity}.txt")
        if not os.path.exists(script_file):
            print(f"Warning: Script file not found for {prog_name}, skipping")
            continue
        
        print(f"Loading chains for {prog_name}")
        chains = parse_script_file(script_file)
        programs_chains_dict[prog_name] = chains
    
    if not programs_chains_dict:
        print("Error: No programs loaded successfully")
        return
    
    print("Generating batch chain CDF")
    plot_chain_cdf_batch(programs_chains_dict)
    print("Generating batch hops CDF")
    plot_hops_cdf_batch(programs_chains_dict)
    print("Combining batch chains")
    chain_combining_batch(programs_chains_dict)
    print("Generating batch tax breakdown")
    tax_bars_batch(programs_chains_dict)
    print("Generating batch heatmap")
    tax_heatmap_batch(programs_chains_dict)
    

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Performance data collection and analysis")
    parser.add_argument("--programName", type=str, help="Name of the program to analyze (single program mode)")
    parser.add_argument("--programs", nargs="+", help="List of programs for batch analysis mode")
    parser.add_argument("--batch", action="store_true", help="Enable batch analysis mode for multiple programs")
    parser.add_argument("--pid", type=int, help="Process ID to collect data from")
    parser.add_argument("--mode", choices=["collect", "analyse", "categorize"], required=True, help="Mode: collect data, analyse existing data, or categorize functions")
    parser.add_argument("--granularity", choices=["function", "dbb"], default="function", help="Granularity level for collection")
    parser.add_argument("--analyses", nargs="+", help="List of analyses to perform")
    parser.add_argument("--record-interval", type=int, default=10, help="Recording interval in seconds (for collect mode)")
    parser.add_argument("--data-dir", type=str, help="Directory for traces (default: data/ next to this script)")
    
    args = parser.parse_args()
    if args.data_dir:
        DATA_DIR = os.path.abspath(args.data_dir)
    
    if args.mode == "collect":
        if args.pid is None:
            parser.error("--pid is required for collect mode")
        if args.programName is None:
            parser.error("--programName is required for collect mode")
        print(f"Collecting perf data for PID {args.pid} with granularity {args.granularity}")
        collect(args.pid, args.record_interval, args.programName, args.granularity)
        print(f"Converting perf data to text format")
        convert(args.programName, args.granularity)
    
    elif args.mode == "analyse":
        if args.batch:
            # Batch analysis mode
            if args.programs is None or len(args.programs) == 0:
                parser.error("--programs is required for batch analysis mode")
            print(f"Running batch analysis on programs: {args.programs} with granularity {args.granularity}")
            batch_work(args.programs, args.analyses, args.granularity)
        else:
            # Single program analysis mode
            if args.programName is None:
                parser.error("--programName is required for single program analysis mode")
            print(f"Running analysis on program: {args.programName} with granularity {args.granularity}")
            work(args.programName, args.analyses, args.granularity)

    elif args.mode == "categorize":
        if args.programName is None:
            parser.error("--programName is required for categorize mode")
        print(f"Categorizing functions in program: {args.programName} with granularity {args.granularity}")
        categorize_chains(args.programName, args.granularity)

