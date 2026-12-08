#!/usr/bin/env python3
"""Plot Fig. 10(b) in the paper's style.

From the MICA LBR trace, this writes:

    fig10b_mica.png            Fig. 10(b): MICA back-and-forth CDFs

The production services in Fig. 10(a) are not part of the artifact. Sizes,
fonts, and colors match the paper's figure, so this plot can be compared
directly with Fig. 10(b). (Fig. 9 is batch_chain_pattern_cycles.png from
accelguide.py.)

    python3 paper_figures.py                        # traces in data/, output in .
    python3 paper_figures.py --data-dir T --out D
"""

import argparse
import os
import sys
from collections import defaultdict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.offsetbox import (AnchoredOffsetbox, DrawingArea,  # noqa: E402
                                  HPacker, TextArea)
from matplotlib.patches import FancyArrowPatch  # noqa: E402

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT_DIR)
import accelguide as ag  # noqa: E402

ag.UNCAT_FILE = os.devnull  # don't append to 'uncategorized'

# ---------------------------------------------------------------- Fig. 10 style
F10_PAIRS = [  # (accelguide pair, (left, right) legend label, color)
    ("compress+rpc", ("Compression", "RPC"), "#B4A7E5"),
    ("rpc+serialization", ("Serialization", "RPC"), "#FF00FF"),
    ("rpc+sync", ("RPC", "Synchronization"), "#48BBC4"),
]
F10_FONT = 7
F10_LINE_W, F10_LEGEND_LW = 1.6, 2.4
F10_AX_W = 1.396                     # panel width in the paper's figure, inches
F10_XMAX = 15


def style(font):
    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Helvetica", "Liberation Sans", "DejaVu Sans"],
        "font.size": font,
    })


def save(fig, out):
    fig.savefig(f"{out}.png", dpi=600)
    plt.close(fig)
    print(f"Wrote {out}.png")


# ================================================================ Fig. 10(b)
def compute_fig10b(chains):
    """Back-and-forth counts per pair, as plot_hops_cdf_batch() in
    accelguide.py computes them. Returns the CDF (%) per pair."""
    skippable = {"mem", "hash", "c_libraries", "miscellaneous", "kernel"}
    hops = defaultdict(list)
    for chain in chains:
        if not chain:
            continue
        cats = [ag.bucketize(func) for func, _ in chain]
        pair, n = [], 0
        for c in cats:
            if c in skippable:
                # a skippable category ends the current pair: record it
                # before resetting, as accelguide.py does
                if len(pair) >= 2:
                    hops["+".join(sorted(pair))].append(n)
                pair, n = [], 0
                continue
            if len(pair) < 2 and c not in pair:
                pair.append(c)
                n = max(0, len(pair) - 1)
            elif pair[-1] == c:
                continue
            elif pair[0] == c:
                n += 1
                pair = [pair[1], c]
            else:
                if len(pair) >= 2:
                    hops["+".join(sorted(pair))].append(n)
                pair, n = [c], 0
        if len(pair) >= 2:
            hops["+".join(sorted(pair))].append(n)

    cdfs = {}
    for pid, _, _ in F10_PAIRS:
        counts = np.array(hops.get(pid, []), dtype=int)
        if counts.size == 0:
            print(f"Warning: no MICA sequences for {pid}")
            continue
        cdfs[pid] = list(100.0 * np.cumsum(np.bincount(counts)) / counts.size)
    return cdfs


def legend_entry(color, left, right):
    """Legend line + 'left <-> right'; the arrow is drawn as a shape so it is
    centered on the capital letters in any font."""
    cap = 0.72 * F10_FONT
    line = DrawingArea(11, cap, 0, 0)
    line.add_artist(Line2D([0, 11], [cap / 2, cap / 2], color=color,
                           lw=F10_LEGEND_LW, solid_capstyle="butt"))
    arrow = DrawingArea(7, cap, 0, 0)
    arrow.add_artist(FancyArrowPatch((0.3, cap / 2), (6.7, cap / 2),
                                     arrowstyle="<|-|>,head_length=1.5,head_width=0.75",
                                     lw=0.45, color="black", shrinkA=0, shrinkB=0))
    return HPacker(children=[line, TextArea(left), arrow, TextArea(right)],
                   align="baseline", pad=0, sep=1.2)


def plot_fig10b(cdfs, out):
    style(F10_FONT)
    fig, ax = plt.subplots(figsize=(3.0, 1.5))
    for pid, _, color in F10_PAIRS:
        if pid not in cdfs:
            continue
        ys = list(cdfs[pid])
        if len(ys) <= F10_XMAX:
            ys += [ys[-1]] * (F10_XMAX + 1 - len(ys))
        ax.plot(np.arange(len(ys)), ys, color=color, lw=F10_LINE_W,
                solid_capstyle="round", clip_on=False)
    ax.set_xlim(0, F10_XMAX)
    ax.set_ylim(0, 100)
    ax.set_xticks([0, 5, 10, 15])
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.set_yticklabels([f"{v}%" for v in (0, 25, 50, 75, 100)])
    ax.set_ylabel("MICA: CDF")
    ax.set_xlabel("Number of back-and-forth executions")
    ax.grid(color="#DDDDDD", lw=0.5)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_linewidth(0.6)
    ax.tick_params(length=2, width=0.6)

    entries = [legend_entry(c, *lbl) for _, lbl, c in F10_PAIRS]
    legend = AnchoredOffsetbox(loc="upper center", frameon=False, pad=0.2,
                               child=HPacker(children=entries, align="top", pad=0, sep=10),
                               bbox_to_anchor=(0.5, 1.0),
                               bbox_transform=fig.transFigure, borderpad=0)
    fig.add_artist(legend)

    # Same panel size as in the paper: F10_AX_W wide, as tall as the y-axis
    # title; the figure grows around it to fit the labels and legend.
    for _ in range(4):
        fig.canvas.draw()
        r = fig.canvas.get_renderer()
        dpi = fig.dpi
        leg = legend.get_window_extent(r)
        bb = ax.get_window_extent(r)
        plot_h = ax.yaxis.label.get_window_extent(r).height / dpi
        left_in = (bb.x0 - ax.yaxis.label.get_window_extent(r).x0) / dpi + 0.02
        right_in = max(0.05, (ax.xaxis.label.get_window_extent(r).x1 - bb.x1) / dpi + 0.02)
        below_in = (bb.y0 - ax.xaxis.label.get_window_extent(r).y0) / dpi + 0.03
        legend_in = leg.height / dpi + 0.08
        width = max(left_in + F10_AX_W + right_in, leg.width / dpi + 0.04)
        height = legend_in + plot_h + below_in
        x0 = left_in + (width - left_in - F10_AX_W - right_in) / 2
        fig.set_size_inches(width, height)
        ax.set_position([x0 / width, below_in / height, F10_AX_W / width, plot_h / height])
    save(fig, out)


# ================================================================ main
def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--data-dir", default=os.path.join(ROOT_DIR, "data"))
    ap.add_argument("--out", default=".")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    path = os.path.join(args.data_dir, "mica_function.txt")
    if not os.path.exists(path):
        sys.exit(f"ERROR: trace not found: {path}")
    print(f"Loading {path}")
    chains = ag.parse_script_file(path)

    cdfs = compute_fig10b(chains)
    plot_fig10b(cdfs, os.path.join(args.out, "fig10b_mica"))


if __name__ == "__main__":
    main()
