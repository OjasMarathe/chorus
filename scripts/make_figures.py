"""Generate Chorus figures from the saved evals/runs/groupby/report.json.

Produces five PNGs in reports/figures/. The architecture diagram (Figure 1) is left to
the user to draw in Excalidraw — the ASCII version in README.md is the fallback.

Figures:
  Figure 2 — Per-voice support comparison (intent vs defacto bars with 95% CIs)
  Figure 3 — Four-voice agreement matrix for the case-study constraints
  Figure 4 — Drift findings breakdown (counts by category)
  Figure 5 — Capability matrix vs prior work (Daikon, Atlas IDE, MAPO/usage-mining,
              LLM-direct extraction, Chorus)
  Figure 6 — Per-caller trust-weight scatter (w_intent vs w_defacto, colored by class)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Rectangle


ROOT = Path(__file__).resolve().parent.parent
REPORT_JSON = ROOT / "evals" / "runs" / "groupby" / "report.json"
OUT_DIR = ROOT / "reports" / "figures"

# Color palette — accessible, paper-style.
C_INTENT = "#1f77b4"     # blue   — designed intent
C_DEFACTO = "#d62728"    # red    — actual usage
C_DOCS = "#2ca02c"       # green  — docs
C_RUNTIME = "#9467bd"    # purple — runtime
C_CHORUS = "#ff7f0e"     # orange — Chorus accent
C_YES = "#A8E6A1"
C_NO = "#F4A8A8"


plt.rcParams.update({
    "font.family": "serif",
    "axes.titlesize": 12,
    "axes.labelsize": 10,
    "xtick.labelsize": 9,
    "ytick.labelsize": 9,
    "legend.fontsize": 9,
    "figure.dpi": 130,
    "savefig.dpi": 200,
    "savefig.bbox": "tight",
})


def _load() -> dict:
    return json.loads(REPORT_JSON.read_text())


# ----- figure 2: per-voice support comparison ---------------------------------

def figure_2_support_comparison(report: dict) -> Path:
    """Side-by-side bars per constraint: intent support vs defacto support, with 95% CI
    error bars. The most interesting constraints are the ones where the bars are far
    apart — those are the latent_bug candidates."""
    intent_ev = {e["constraint_id"]: e for e in
                 report["spec_intent"]["accepted"]
                 + report["spec_intent"]["ambiguous"]
                 + report["spec_intent"]["rejected"]}
    defacto_ev = {e["constraint_id"]: e for e in
                  report["spec_defacto"]["accepted"]
                  + report["spec_defacto"]["ambiguous"]
                  + report["spec_defacto"]["rejected"]}
    # Show constraints that appear in either voice with non-trivial support.
    candidates = sorted(
        set(intent_ev) | set(defacto_ev),
        key=lambda cid: -max(intent_ev.get(cid, {}).get("support", 0),
                              defacto_ev.get(cid, {}).get("support", 0)),
    )
    # Keep top-8 by max support.
    candidates = candidates[:8]

    n = len(candidates)
    x = np.arange(n)
    width = 0.38

    intent_sup = [intent_ev.get(c, {}).get("support", 0.0) for c in candidates]
    defacto_sup = [defacto_ev.get(c, {}).get("support", 0.0) for c in candidates]
    def _err_pair(ev_map, ids):
        # Clamp to >= 0 to satisfy matplotlib (rounding can produce tiny negatives).
        lows = [max(0.0, ev_map.get(c, {}).get("support", 0.0) - ev_map.get(c, {}).get("ci_low", 0.0)) for c in ids]
        highs = [max(0.0, ev_map.get(c, {}).get("ci_high", 0.0) - ev_map.get(c, {}).get("support", 0.0)) for c in ids]
        return [lows, highs]

    intent_err = _err_pair(intent_ev, candidates)
    defacto_err = _err_pair(defacto_ev, candidates)

    fig, ax = plt.subplots(figsize=(10, 4.5))
    bars_i = ax.bar(x - width/2, intent_sup, width, yerr=intent_err, capsize=3, color=C_INTENT, edgecolor="black", linewidth=0.5, label="Spec_intent (w_intent)")
    bars_d = ax.bar(x + width/2, defacto_sup, width, yerr=defacto_err, capsize=3, color=C_DEFACTO, edgecolor="black", linewidth=0.5, label="Spec_defacto (w_defacto)")

    # Annotate any constraint where the gap >= 0.15 (latent_bug threshold).
    for i, c in enumerate(candidates):
        gap = intent_sup[i] - defacto_sup[i]
        if abs(gap) >= 0.15:
            h = max(intent_sup[i], defacto_sup[i]) + 0.05
            ax.annotate("latent\nbug",
                        xy=(x[i], h), ha="center", va="bottom",
                        fontsize=8, color="#A04040",
                        bbox=dict(boxstyle="round,pad=0.2", facecolor="#FFF0F0", edgecolor="#A04040", linewidth=0.8))

    ax.axhline(0.6, linestyle="--", color="gray", linewidth=0.8, label="accept floor = 0.60")
    ax.set_xticks(x)
    ax.set_xticklabels([c.replace("_", "\n", 1) for c in candidates], rotation=0, fontsize=8)
    ax.set_ylabel("constraint support (weighted)")
    ax.set_ylim(0, 1.15)
    ax.set_title("Per-voice support for candidate spec constraints  ·  itertools.groupby\n"
                 "where the intent and defacto bars diverge, Chorus emits a latent_bug finding")
    ax.legend(loc="upper right")
    fig.tight_layout()
    path = OUT_DIR / "figure_2_voice_support.png"
    fig.savefig(path)
    plt.close(fig)
    return path


# ----- figure 3: four-voice agreement matrix ---------------------------------

def figure_3_agreement_matrix(report: dict) -> Path:
    """Yes/No matrix: 4 voices × N constraints, color-coded. Each row a constraint,
    each column a voice. Green = constraint accepted/present in that voice; red = absent."""
    intent_ids = {e["constraint_id"] for e in report["spec_intent"]["accepted"]}
    defacto_ids = {e["constraint_id"] for e in report["spec_defacto"]["accepted"]}
    docs_ids = {e["constraint_id"] for e in report["spec_docs"]}
    runtime_ids = {e["constraint_id"] for e in report["spec_runtime"] if e["support"] > 0}

    constraints_to_show = sorted(intent_ids | defacto_ids | docs_ids | runtime_ids)

    voices = ["intent", "defacto", "docs", "runtime"]
    voice_sets = [intent_ids, defacto_ids, docs_ids, runtime_ids]

    n_rows = len(constraints_to_show)
    n_cols = len(voices)
    cell_w = 1.4
    cell_h = 0.9

    fig, ax = plt.subplots(figsize=(7.5, max(2.5, 0.85 * n_rows + 1.4)))
    for r, cid in enumerate(constraints_to_show):
        for c, (vname, vset) in enumerate(zip(voices, voice_sets)):
            present = cid in vset
            ax.add_patch(Rectangle(
                (c * cell_w, n_rows - r - 1), cell_w, cell_h,
                facecolor=C_YES if present else C_NO,
                edgecolor="black", linewidth=0.6,
            ))
            ax.text(c * cell_w + cell_w / 2, n_rows - r - 1 + cell_h / 2,
                    "Yes" if present else "No",
                    ha="center", va="center", fontsize=11, fontweight="bold")

    # Headers.
    for c, vname in enumerate(voices):
        ax.text(c * cell_w + cell_w / 2, n_rows + 0.08, vname,
                ha="center", va="bottom", fontsize=10, fontweight="bold")
    # Row labels (constraint IDs).
    for r, cid in enumerate(constraints_to_show):
        ax.text(-0.2, n_rows - r - 1 + cell_h / 2, cid,
                ha="right", va="center", fontsize=9, family="monospace")

    ax.set_xlim(-4.5, n_cols * cell_w + 0.2)
    ax.set_ylim(-0.3, n_rows + 0.9)
    ax.set_aspect("equal")
    ax.spines[:].set_visible(False)
    ax.set_xticks([]); ax.set_yticks([])
    ax.set_title("Four-voice agreement matrix  ·  itertools.groupby\n"
                 "rows = candidate constraints; columns = voices  ·  green = voice supports the constraint",
                 fontsize=11, pad=14)
    fig.tight_layout()
    path = OUT_DIR / "figure_3_agreement_matrix.png"
    fig.savefig(path)
    plt.close(fig)
    return path


# ----- figure 4: drift findings breakdown ------------------------------------

def figure_4_drift_breakdown(report: dict) -> Path:
    """Horizontal bar of finding counts by category."""
    findings = report["drift_findings"]
    categories = ["consensus_zone", "stale_docs", "caller_misuse", "behavior_bug", "latent_bug"]
    colors = {
        "consensus_zone": "#888888",
        "stale_docs": "#deb887",
        "caller_misuse": "#e6a23c",
        "behavior_bug": "#c0392b",
        "latent_bug": C_CHORUS,
    }
    counts = {c: 0 for c in categories}
    for f in findings:
        counts[f["kind"]] = counts.get(f["kind"], 0) + 1

    fig, ax = plt.subplots(figsize=(8, 3.5))
    y = np.arange(len(categories))
    vals = [counts[c] for c in categories]
    cols = [colors[c] for c in categories]
    bars = ax.barh(y, vals, color=cols, edgecolor="black", linewidth=0.5)
    for bar, v in zip(bars, vals):
        if v > 0:
            ax.text(bar.get_width() + 0.05, bar.get_y() + bar.get_height() / 2,
                    str(v), va="center", fontsize=10, fontweight="bold")

    ax.set_yticks(y)
    ax.set_yticklabels(categories, fontsize=10)
    ax.set_xlabel("# findings")
    ax.set_xlim(0, max(vals) + 1 if vals else 1)
    ax.set_title("Drift findings by category  ·  itertools.groupby case study\n"
                 "latent_bug is the killer finding — intent voice asserts a constraint defacto does not respect",
                 fontsize=11)
    # Annotate the latent_bug bar.
    lbi = categories.index("latent_bug")
    if vals[lbi] > 0:
        ax.annotate("  ← arg0_sorted_before_call",
                    xy=(vals[lbi], y[lbi]),
                    xytext=(vals[lbi] + 0.4, y[lbi]),
                    fontsize=9, va="center", color="#A04000")

    fig.tight_layout()
    path = OUT_DIR / "figure_4_drift_breakdown.png"
    fig.savefig(path)
    plt.close(fig)
    return path


# ----- figure 5: capability matrix vs prior work -----------------------------

def figure_5_capability_matrix() -> Path:
    """Static capability matrix — not data-driven, encodes the related-work positioning."""
    methods = [
        "Docstring\nextraction",
        "Daikon\n(runtime traces)",
        "MAPO / API\nusage mining",
        "LLM-direct\nspec extraction",
        "Chorus\n(this work)",
    ]
    capabilities = [
        "Works on legacy code\nwithout running it",
        "Mines spec from\ncaller consensus",
        "Surfaces designer-vs-user\ndrift (intent ≠ defacto)",
        "Confidence intervals\non each constraint",
        "Outputs draft\nformal spec (Lean)",
        "LLM in the loop but\nnot the source of constraints",
    ]
    # rows = capability; cols = method
    grid = [
        # docs, daikon, mapo, llm-direct, chorus
        [True,  False, True,  True,  True ],   # legacy/static
        [False, False, True,  False, True ],   # caller consensus
        [False, False, False, False, True ],   # designer-vs-user
        [False, True,  True,  False, True ],   # CIs (Daikon has invariant inference confidence; MAPO has support thresholds)
        [False, False, False, True,  True ],   # formal output
        [True,  True,  True,  False, True ],   # ground-truth (LLM-direct trusts the LLM)
    ]

    n_rows = len(capabilities)
    n_cols = len(methods)
    cell_w = 1.5
    cell_h = 1.0

    fig, ax = plt.subplots(figsize=(13, 0.95 * n_rows + 2.0))

    for r in range(n_rows):
        for c in range(n_cols):
            covered = grid[r][c]
            color = C_YES if covered else C_NO
            ax.add_patch(Rectangle((c * cell_w, n_rows - r - 1), cell_w, cell_h,
                                   facecolor=color, edgecolor="black", linewidth=1))
            ax.text(c * cell_w + cell_w / 2, n_rows - r - 1 + cell_h / 2,
                    "Yes" if covered else "No",
                    ha="center", va="center", fontsize=13, fontweight="bold")

    # Method headers.
    for c, m in enumerate(methods):
        ax.text(c * cell_w + cell_w / 2, n_rows + 0.15, m,
                ha="center", va="bottom", fontsize=10, fontweight="bold")
    # Capability row labels.
    for r, cap in enumerate(capabilities):
        ax.text(-0.25, n_rows - r - 1 + cell_h / 2, cap,
                ha="right", va="center", fontsize=10)
    # Highlight the Chorus column.
    ax.add_patch(Rectangle(((n_cols - 1) * cell_w, 0), cell_w, n_rows,
                            fill=False, edgecolor=C_CHORUS, linewidth=3))

    ax.set_xlim(-7.5, n_cols * cell_w + 0.2)
    ax.set_ylim(-0.3, n_rows + 1.2)
    ax.set_aspect("equal")
    ax.spines[:].set_visible(False)
    ax.set_xticks([]); ax.set_yticks([])
    ax.set_title("Capability comparison vs. prior-work spec-elicitation techniques\n"
                 "Chorus is the only method covering both caller-consensus mining AND intent-vs-defacto drift detection",
                 fontsize=12, pad=14)
    fig.tight_layout()
    path = OUT_DIR / "figure_5_capability_matrix.png"
    fig.savefig(path)
    plt.close(fig)
    return path


# ----- figure 6: trust-weight scatter ----------------------------------------

def figure_6_trust_scatter(report: dict) -> Path:
    """Scatter w_intent vs w_defacto per call site, colored by caller class."""
    sites = report["call_sites"]
    fig, ax = plt.subplots(figsize=(7.5, 6))

    def classify(s) -> str:
        if s["is_test_code"]:
            return "test"
        if s["is_internal_caller"]:
            return "internal"
        if "scripts_user" in s["features"]["file_path"]:
            return "user script"
        return "external"

    class_colors = {"test": "#1f77b4", "internal": "#2ca02c", "external": "#d62728", "user script": "#ff7f0e"}

    for cls, color in class_colors.items():
        xs = [s["w_intent"] for s in sites if classify(s) == cls]
        ys = [s["w_defacto"] for s in sites if classify(s) == cls]
        if xs:
            ax.scatter(xs, ys, c=color, label=f"{cls}  (n={len(xs)})",
                       s=80, alpha=0.75, edgecolors="black", linewidths=0.5)

    ax.set_xlabel("w_intent  →  more intent-bearing")
    ax.set_ylabel("w_defacto  →  more defacto-bearing")
    ax.set_xlim(0, 3.0)
    ax.set_ylim(0, 3.0)
    ax.axline((1.0, 1.0), slope=1, color="gray", linestyle=":", linewidth=0.8)
    ax.set_title("Caller trust weights  ·  itertools.groupby case study\n"
                 "tests and internal callers carry more intent weight; user scripts and external callers, more defacto",
                 fontsize=11)
    ax.legend(loc="lower right")
    ax.grid(True, alpha=0.3)

    fig.tight_layout()
    path = OUT_DIR / "figure_6_trust_scatter.png"
    fig.savefig(path)
    plt.close(fig)
    return path


# ----- main ------------------------------------------------------------------

def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    report = _load()
    # Figures 2, 3, 4 in the report — Markdown PNG embeds.
    # (The "four-voice agreement matrix" and "capability matrix vs prior work" are
    # rendered as Markdown tables in the report itself rather than as figures, because
    # they are tabular data — a colored Yes/No grid adds no analytical value beyond
    # what a well-formatted table gives. The helper functions for those grids remain
    # in this file for completeness but are not called from main().)
    p2 = figure_2_support_comparison(report); print(f"  wrote {p2}")
    p4 = figure_4_drift_breakdown(report);    print(f"  wrote {p4}  (Figure 3 in the report)")
    p6 = figure_6_trust_scatter(report);      print(f"  wrote {p6}  (Figure 4 in the report)")
    print()
    print("Done. Embed via Markdown image syntax in reports/Chorus_Report.md.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
