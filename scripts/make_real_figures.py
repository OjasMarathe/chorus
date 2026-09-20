"""Publication-quality figures for the real-data Chorus study — vector PDF output.

These are the figures the *upgraded* paper uses (the synthetic-corpus figures are retired).
Output is vector PDF (crisp at any zoom, the arXiv/IEEE standard). The architecture
diagram is authored separately in TikZ (figures/architecture.tex) per the reviewer-friendly
convention for CS papers.

Figures produced:
  fig_signal_separation.pdf — None-guard rate by caller property (THE headline)
  fig_corpus_summary.pdf    — call sites mined per target function, with drift findings
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# --- self-heal the macOS Homebrew pyexpat/libexpat symbol mismatch ---
# Python 3.14.6's pyexpat needs expat >= 2.7.2, but macOS ships an older /usr/lib one that
# shadows it. We re-exec once with DYLD pointed at Homebrew's expat so matplotlib imports.
_BREW_EXPAT = "/opt/homebrew/opt/expat/lib"
if os.path.isdir(_BREW_EXPAT) and not os.environ.get("_CHORUS_DYLD_FIXED"):
    os.environ["DYLD_LIBRARY_PATH"] = _BREW_EXPAT + ":" + os.environ.get("DYLD_LIBRARY_PATH", "")
    os.environ["_CHORUS_DYLD_FIXED"] = "1"
    os.execv(sys.executable, [sys.executable] + sys.argv)

import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
REAL = ROOT / "evals" / "runs" / "real"
OUT = ROOT / "reports" / "figures"

# ---- restrained, paper-grade style (no LaTeX dependency) ----
mpl.rcParams.update({
    "font.family": "serif",
    "font.serif": ["DejaVu Serif", "Times New Roman", "Georgia"],
    "font.size": 10,
    "axes.titlesize": 11,
    "axes.labelsize": 10,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "xtick.labelsize": 9,
    "ytick.labelsize": 9,
    "legend.fontsize": 9,
    "legend.frameon": False,
    "figure.dpi": 150,
    "savefig.bbox": "tight",
    "pdf.fonttype": 42,   # embed TrueType so text stays selectable/vector
})

# Colorblind-safe (Okabe-Ito subset)
C_GUARD = "#0072B2"     # blue  — guarded (careful)
C_RISK = "#D55E00"      # vermilion — unguarded (risk)
C_NEUTRAL = "#666666"
C_LINE = "#999999"


def _load(name):
    return json.loads((REAL / name).read_text())


def fig_signal_separation():
    d = _load("signal_separation.json")
    overall = d["overall"]["guard_rate"]

    # Two properties, each with pos/neg group.
    props = [("type annotations", "typed", "untyped"),
             ("test code", "test file", "non-test file")]
    labels, rates, los, his, colors = [], [], [], [], []
    for key, pos_lbl, neg_lbl in props:
        sig = d["signals"][key]
        for grp, lbl in ((sig["positive"], pos_lbl), (sig["negative"], neg_lbl)):
            labels.append(lbl)
            rates.append(grp["guard_rate"])
            los.append(grp["guard_rate"] - grp["ci"][0])
            his.append(grp["ci"][1] - grp["guard_rate"])
            colors.append(C_GUARD)

    fig, ax = plt.subplots(figsize=(6.4, 3.4))
    x = np.arange(len(labels))
    # group separators: 0,1 = typing; 2,3 = test
    ax.bar(x, rates, yerr=[los, his], capsize=4, color=colors, width=0.62,
           edgecolor="black", linewidth=0.6, error_kw={"ecolor": "#333333", "lw": 1})
    ax.axhline(overall, ls="--", lw=1, color=C_LINE)
    ax.text(len(labels) - 0.5, overall + 0.015, f"overall {overall:.0%}",
            ha="right", va="bottom", fontsize=8, color=C_NEUTRAL)

    for xi, r in zip(x, rates):
        ax.text(xi, r + 0.06, f"{r:.0%}", ha="center", va="bottom", fontsize=9, fontweight="bold")

    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylabel("None-guard rate")
    ax.set_ylim(0, 1.05)
    ax.set_yticks(np.arange(0, 1.01, 0.25))
    ax.set_yticklabels([f"{v:.0%}" for v in np.arange(0, 1.01, 0.25)])
    # group brackets
    ax.text(0.5, -0.22, "type annotations", ha="center", va="top", fontsize=9,
            style="italic", color=C_NEUTRAL, transform=ax.get_xaxis_transform())
    ax.text(2.5, -0.22, "test membership", ha="center", va="top", fontsize=9,
            style="italic", color=C_NEUTRAL, transform=ax.get_xaxis_transform())
    ax.set_title("Do callers guard a documented None return?  (re.match + re.search, n=186)")

    fig.tight_layout()
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / "fig_signal_separation.pdf")
    fig.savefig(OUT / "fig_signal_separation.png", dpi=200)  # png preview too
    plt.close(fig)
    print(f"  wrote {OUT/'fig_signal_separation.pdf'}")


def fig_corpus_summary():
    summ = _load("mining_summary.json")
    # order by site count
    items = sorted(summ.items(), key=lambda kv: kv[1]["n_sites"], reverse=True)
    names = [k for k, _ in items]
    sites = [v["n_sites"] for _, v in items]
    repos = [v["n_repos"] for _, v in items]

    fig, ax = plt.subplots(figsize=(6.4, 3.2))
    y = np.arange(len(names))
    ax.barh(y, sites, color=C_GUARD, edgecolor="black", linewidth=0.6, height=0.6)
    for yi, (s, r) in enumerate(zip(sites, repos)):
        ax.text(s + 5, yi, f"{s}  ({r} repos)", va="center", fontsize=8.5, color=C_NEUTRAL)
    ax.set_yticks(y)
    ax.set_yticklabels(names, fontfamily="monospace", fontsize=9)
    ax.invert_yaxis()
    ax.set_xlabel("real call sites mined")
    ax.set_xlim(0, max(sites) * 1.25)
    ax.set_title("Corpus: 957 real call sites across 30 popular Python repositories")
    fig.tight_layout()
    fig.savefig(OUT / "fig_corpus_summary.pdf")
    fig.savefig(OUT / "fig_corpus_summary.png", dpi=200)
    plt.close(fig)
    print(f"  wrote {OUT/'fig_corpus_summary.pdf'}")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    fig_signal_separation()
    fig_corpus_summary()
    print("done.")


if __name__ == "__main__":
    main()
