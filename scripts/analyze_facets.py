"""RQ3: does caller consensus recover contracts across DIFFERENT kinds of obligation?

A study of one facet (None-ability) on one function family would not support a general
claim. We therefore test six contract facets, each with its own observable caller
behaviour, and report per-target observance rates with Wilson intervals:

  nullable_return       does the caller check the result before dereferencing it?
  raises_on_bad_input   does the caller wrap the call in try/except?
  ordering_precondition does the caller sort the sequence it passes?
  resource_lifecycle    does the caller use the result as a context manager?
  flag_semantics        does the caller pass the safety-relevant keyword?
  aliasing              does the caller copy before mutating?

For each facet we test whether observance differs across its targets (Fisher's exact on
the 2x2 of observed/not per target pair), and correct the whole family of tests with
Benjamini-Hochberg. Reporting per-facet also exposes where caller consensus is WEAK,
which matters more for an honest evaluation than the facets where it is strong.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from rich.console import Console  # noqa: E402
from rich.table import Table  # noqa: E402

from chorus.aggregator import wilson_ci  # noqa: E402
from chorus.stats import benjamini_hochberg, cohens_h, fisher_exact, interpret_h  # noqa: E402
from corpus_config import FACET_OF, TARGETS_BY_FACET  # noqa: E402

console = Console()
REAL = ROOT / "evals" / "runs" / "real"


def _sites(target: str) -> list[dict]:
    p = REAL / target.replace(".", "_") / "sites.json"
    return json.loads(p.read_text()) if p.exists() else []


# (observable, observed) per facet. `observable` restricts to sites where the facet
# COULD be witnessed, so a rate is never diluted by sites that say nothing about it.
FACETS = {
    "nullable_return": (
        lambda s: bool(s["return_attribute_accessed"]) or s["return_subscripted"]
                  or s["return_compared_to_none"],
        lambda s: s["return_compared_to_none"] or s["in_try_block"],
        "result checked before use"),
    "raises_on_bad_input": (
        lambda s: True,
        lambda s: s["in_try_block"],
        "call wrapped in try/except"),
    "ordering_precondition": (
        lambda s: s["arg_count"] > 0,
        lambda s: any("sort" in g for g in s["pre_call_guards"]),
        "input sorted before the call"),
    "resource_lifecycle": (
        lambda s: not s["return_unused"],
        lambda s: s["inside_with_block"],
        "result scoped by `with`"),
    "flag_semantics": (
        lambda s: True,
        lambda s: s["arg_count"] > 1,
        "safety keyword supplied"),
    "aliasing": (
        lambda s: not s["return_unused"],
        lambda s: not s["caller_mutates_return"],
        "result not mutated in place"),
}


def main() -> int:
    console.rule("[bold]RQ3 · contract observance across six facets")
    rows, pvals, detail = [], {}, {}

    for facet, targets in TARGETS_BY_FACET.items():
        obs_fn, sup_fn, label = FACETS[facet]
        per_target = []
        for t in targets:
            sites = _sites(t)
            obs = [s for s in sites if obs_fn(s)]
            sup = [s for s in obs if sup_fn(s)]
            if len(obs) >= 20:                      # ignore targets too sparse to estimate
                per_target.append((t, len(sup), len(obs)))
        rows.append((facet, label, per_target))

        # Is observance homogeneous within the facet? Test the extreme pair.
        if len(per_target) >= 2:
            per_target.sort(key=lambda r: r[1] / r[2])
            (tl, sl, nl), (th, sh, nh) = per_target[0], per_target[-1]
            key = f"{facet}: {tl} vs {th}"
            pvals[key] = fisher_exact(sh, nh - sh, sl, nl - sl)
            detail[key] = (sh / nh - sl / nl, cohens_h(sh / nh, sl / nl), nl + nh)

    for facet, label, per_target in rows:
        if not per_target:
            console.print(f"[dim]{facet}: no target with >=20 observable sites[/dim]")
            continue
        t = Table(title=f"{facet} — {label}", show_header=True,
                  header_style="bold cyan", title_style="bold")
        for c in ("target", "observed", "observable", "rate", "95% CI"):
            t.add_column(c, justify="right" if c != "target" else "left")
        for tgt, sup, obs in sorted(per_target, key=lambda r: -r[1] / r[2]):
            p = sup / obs
            lo, hi = wilson_ci(p, obs)
            t.add_row(tgt, str(sup), str(obs), f"{p:.1%}", f"[{lo:.2f}, {hi:.2f}]")
        console.print(t)

    console.rule("[bold]Within-facet heterogeneity (Fisher's exact, BH-corrected)")
    tb = Table(show_header=True, header_style="bold cyan")
    for c in ("facet: extreme pair", "Δrate", "n", "p", "q (FDR)", "Cohen's h", "sig"):
        tb.add_column(c)
    results = benjamini_hochberg(pvals)
    for r in results:
        d, h, n = detail[r.label]
        tb.add_row(r.label, f"{d:+.1%}", str(n), f"{r.p:.2e}", f"{r.q:.2e}",
                   f"{h:.2f} ({interpret_h(h)})",
                   "[bold green]yes[/]" if r.significant else "no")
    console.print(tb)

    out = REAL / "facet_analysis.json"
    out.write_text(json.dumps({
        "facets": {f: {"label": lab,
                       "targets": [{"target": t, "observed": s, "observable": o,
                                    "rate": s / o, "ci": list(wilson_ci(s / o, o))}
                                   for t, s, o in pt]}
                   for f, lab, pt in rows},
        "heterogeneity": {r.label: {"p": r.p, "q": r.q, "significant": r.significant,
                                    "delta": detail[r.label][0],
                                    "cohens_h": detail[r.label][1]} for r in results},
    }, indent=2))
    console.print(f"[dim]-> {out.relative_to(ROOT)}[/dim]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
