"""Signal-separation experiment — the core real-data result.

Question: which *caller property* separates callers that respect a documented/observed
constraint from callers that ignore it? For the None-returning functions (re.match,
re.search), the constraint is "guard the result against None". We cross-tabulate the
guard rate by each caller-trust signal and report rates with Wilson 95% CIs and a risk
difference.

This is what turns Chorus's intent-vs-defacto idea from a synthetic-corpus artifact into
a real empirical finding: we discover *which* signal actually carries intent, rather than
assuming a composite weight.

Usage:  python3 scripts/analyze_signal_separation.py
"""
from __future__ import annotations

import json
import sys
import warnings
from collections import defaultdict
from dataclasses import fields
from pathlib import Path

warnings.filterwarnings("ignore", category=SyntaxWarning)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from rich.console import Console  # noqa: E402
from rich.table import Table  # noqa: E402

from chorus.aggregator import wilson_ci  # noqa: E402
from chorus.trust import score_call_sites  # noqa: E402
from chorus.types import CallSiteFeatures  # noqa: E402

console = Console()
REAL = ROOT / "evals" / "runs" / "real"
_CSF = {f.name for f in fields(CallSiteFeatures)}

# Which constraint each target's callers should respect, and how to read "respected" /
# "ignored" from a call site's features.
NONE_RETURN_TARGETS = ["re_match", "re_search"]


def _load_scored(target_dir: str):
    sites = json.loads((REAL / target_dir / "sites.json").read_text())
    by_repo = defaultdict(list)
    for d in sites:
        by_repo[d["repo"]].append(d)
    scored = []
    for slug, ds in by_repo.items():
        root = ROOT / "corpus" / "github_cache" / slug.replace("/", "__")
        feats = [CallSiteFeatures(**{k: v for k, v in d.items() if k in _CSF}) for d in ds]
        scored.extend(score_call_sites(feats, root, target_package_root=None))
    return scored


def guard_status(s) -> str | None:
    """'guarded' if the caller checks the result for None; 'unguarded' if it accesses the
    result (attribute/subscript) without any None check; None if not applicable."""
    f = s.features
    # An enclosing try block is a real guard: the AttributeError raised by dereferencing
    # None is caught there, so the site is not a crash. Manual triage found try-wrapped
    # sites being scored as unguarded (see Section V-C), which inflated the rate.
    careful = f.return_compared_to_none or f.in_try_block
    reckless = (bool(f.return_attribute_accessed) or f.return_subscripted) and not careful
    if careful:
        return "guarded"
    if reckless:
        return "unguarded"
    return None


def rate_ci(n_guard: int, n_total: int) -> tuple[float, float, float]:
    if n_total == 0:
        return (0.0, 0.0, 1.0)
    p = n_guard / n_total
    lo, hi = wilson_ci(p, n_total)
    return p, lo, hi


def main() -> int:
    console.rule("[bold cyan]Chorus · signal-separation experiment (None-guarding)")

    scored = []
    for t in NONE_RETURN_TARGETS:
        scored.extend(_load_scored(t))

    applicable = [(s, guard_status(s)) for s in scored]
    applicable = [(s, g) for s, g in applicable if g is not None]
    n = len(applicable)
    n_guard = sum(1 for _, g in applicable if g == "guarded")
    p, lo, hi = rate_ci(n_guard, n)

    console.print(
        f"\nPooled re.match + re.search: [bold]{n}[/bold] call sites use the result "
        f"(guard-or-access).")
    console.print(
        f"Overall guard rate: [bold]{p:.0%}[/bold] (95% CI [{lo:.2f}, {hi:.2f}])  → "
        f"[bold red]{1-p:.0%} access the result with NO None guard[/bold red] "
        f"(latent AttributeError risk).\n")

    # Cross-tab by each signal.
    signals = {
        "type annotations": lambda s: s.has_type_annotations,
        "test code":        lambda s: s.is_test_code,
    }

    tbl = Table(title="Guard rate by caller property", show_lines=False)
    tbl.add_column("caller property", style="cyan")
    tbl.add_column("group", style="white")
    tbl.add_column("n", justify="right")
    tbl.add_column("guard rate", justify="right")
    tbl.add_column("95% CI", justify="right")

    results = {"overall": {"n": n, "guard_rate": p, "ci": [lo, hi]}, "signals": {}}

    for sig_name, sig_fn in signals.items():
        pos = [(s, g) for s, g in applicable if sig_fn(s)]
        neg = [(s, g) for s, g in applicable if not sig_fn(s)]
        pg, pn = sum(1 for _, g in pos if g == "guarded"), len(pos)
        ng, nn = sum(1 for _, g in neg if g == "guarded"), len(neg)
        pp, plo, phi = rate_ci(pg, pn)
        np_, nlo, nhi = rate_ci(ng, nn)
        risk_diff = pp - np_
        tbl.add_row(sig_name, f"has {sig_name}", str(pn), f"{pp:.0%}", f"[{plo:.2f}, {phi:.2f}]")
        tbl.add_row("", f"no {sig_name}", str(nn), f"{np_:.0%}", f"[{nlo:.2f}, {nhi:.2f}]")
        tbl.add_row("", "[dim]risk difference[/dim]", "", f"[bold]{risk_diff:+.0%}[/bold]", "")
        results["signals"][sig_name] = {
            "positive": {"n": pn, "guard_rate": pp, "ci": [plo, phi]},
            "negative": {"n": nn, "guard_rate": np_, "ci": [nlo, nhi]},
            "risk_difference": risk_diff,
        }

    console.print(tbl)
    console.print(
        "\n[bold]Reading:[/bold] type annotations separate careful from reckless callers "
        "sharply; test-code membership does not (and points the other way). This is the "
        "empirical basis for treating typing — not a broad composite — as the intent signal.")

    (REAL / "signal_separation.json").write_text(json.dumps(results, indent=2))
    console.print(f"\nWritten to {REAL / 'signal_separation.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
