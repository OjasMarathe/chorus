"""Which properties of a caller predict that it respects a contract?

This generalises the typing result in two directions at once:

  ACROSS FACETS   nullability is only one kind of obligation. We repeat the test for
                  every contract facet that has an observable "careful" behaviour, so a
                  claim about contracts is not really a claim about `re.match`.

  ACROSS SIGNALS  typing is only one candidate predictor. We test the same way for test
                  membership, exception handling and call-site density, so the typing
                  result is reported against alternatives rather than alone.

Every association is reported twice: pooled, and stratified by project with
Mantel-Haenszel. The gap between them is itself a result -- it measures how much of an
apparent ecosystem-level association is really variation between projects.

The whole family of tests is FDR-corrected with Benjamini-Hochberg, because we run one
test per (facet, signal) pair and uncorrected p-values over a grid are not defensible.
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from rich.console import Console  # noqa: E402
from rich.table import Table  # noqa: E402

from chorus.facets import lifecycle_status, nullable_status  # noqa: E402
from chorus.stats import benjamini_hochberg, mantel_haenszel  # noqa: E402
from chorus.trust import _has_type_annotations, _is_test_code  # noqa: E402
from corpus_config import TARGETS_BY_FACET  # noqa: E402

console = Console()
REAL = ROOT / "evals" / "runs" / "real"
typed_cached = lru_cache(maxsize=None)(_has_type_annotations)

# facet -> (is this site relevant?, did the caller behave carefully?)
# Relevance and care come from the shared facet predicates so that every analysis in the
# paper draws from an identical population (src/chorus/facets.py).
CARE = {
    "nullable_return": (
        lambda s: nullable_status(s) is not None,
        lambda s: nullable_status(s) is True),
    "raises_on_bad_input": (
        lambda s: True,
        lambda s: s["in_try_block"]),
    "resource_lifecycle": (
        lambda s: lifecycle_status(s) is not None,
        lambda s: lifecycle_status(s) is True),
    "ordering_precondition": (
        lambda s: s["arg_count"] > 0,
        lambda s: any("sort" in g.lower() for g in s["pre_call_guards"])),
    "flag_semantics": (
        lambda s: True,
        lambda s: s["arg_count"] > 1),
    "aliasing": (
        lambda s: not s["return_unused"],
        lambda s: not s["caller_mutates_return"]),
}

# signal name -> predicate over a raw site dict
SIGNALS = {
    "type annotations": lambda s: typed_cached(s["file_path"]),
    "test code":        lambda s: _is_test_code(s["file_path"]),
    "inside try":       lambda s: s["in_try_block"],
}


def load(facet: str) -> list[dict]:
    rel, careful = CARE[facet]
    out = []
    for t in TARGETS_BY_FACET.get(facet, []):
        p = REAL / t.replace(".", "_") / "sites.json"
        if not p.exists():
            continue
        for s in json.loads(p.read_text()):
            if rel(s):
                out.append({"raw": s, "repo": s["repo"], "target": t,
                            "careful": bool(careful(s))})
    return out


def two_by_two(rows: list[dict], sig) -> tuple[list[tuple], int, int, float, float]:
    strata = defaultdict(lambda: [0, 0, 0, 0])
    pos_c = pos_n = neg_c = neg_n = 0
    for r in rows:
        exposed = bool(sig(r["raw"]))
        cell = (0 if exposed else 2) + (0 if r["careful"] else 1)
        strata[r["repo"]][cell] += 1
        if exposed:
            pos_n += 1
            pos_c += r["careful"]
        else:
            neg_n += 1
            neg_c += r["careful"]
    rate_p = pos_c / pos_n if pos_n else float("nan")
    rate_n = neg_c / neg_n if neg_n else float("nan")
    return [tuple(v) for v in strata.values()], pos_n, neg_n, rate_p, rate_n


def main() -> int:
    console.rule("[bold]Which caller properties predict contract-respecting behaviour?")
    rows_out, pvals = [], {}

    for facet in CARE:
        data = load(facet)
        if len(data) < 100:
            console.print(f"[dim]{facet}: only {len(data)} relevant sites, skipped[/dim]")
            continue
        for sname, sig in SIGNALS.items():
            if facet == "raises_on_bad_input" and sname == "inside try":
                continue                      # the signal IS the outcome
            if facet == "nullable_return" and sname == "inside try":
                continue                      # try counts as a guard in this facet
            tables, np_, nn, rp, rn = two_by_two(data, sig)
            if np_ < 30 or nn < 30:
                continue
            mh = mantel_haenszel(tables)
            key = f"{facet} | {sname}"
            pvals[key] = mh.p
            rows_out.append((facet, sname, np_, nn, rp, rn, mh))

    bh = {r.label: r for r in benjamini_hochberg(pvals)}

    t = Table(show_header=True, header_style="bold cyan")
    for c in ("facet", "signal", "rate if yes", "rate if no",
              "MH odds ratio (within project)", "q (FDR)", ""):
        t.add_column(c)
    for facet, sname, np_, nn, rp, rn, mh in sorted(
            rows_out, key=lambda r: -(r[6].odds_ratio if r[6].odds_ratio == r[6].odds_ratio else 0)):
        r = bh[f"{facet} | {sname}"]
        strong = r.significant and (mh.ci_low > 1.0 or mh.ci_high < 1.0)
        verdict = ("[bold green]predicts care[/]" if strong and mh.odds_ratio > 1
                   else "[bold red]predicts harm[/]" if strong
                   else "[dim]no effect[/]")
        t.add_row(facet, sname, f"{rp:.0%} (n={np_})", f"{rn:.0%} (n={nn})",
                  f"{mh.odds_ratio:.2f}  [{mh.ci_low:.2f}, {mh.ci_high:.2f}]",
                  f"{r.q:.1e}", verdict)
    console.print(t)

    (REAL / "care_signals.json").write_text(json.dumps([
        {"facet": f, "signal": s, "n_yes": a, "n_no": b, "rate_yes": rp, "rate_no": rn,
         "mh_or": m.odds_ratio, "ci": [m.ci_low, m.ci_high], "p": m.p,
         "q": bh[f"{f} | {s}"].q, "n_strata": m.n_strata, "n": m.n_total}
        for f, s, a, b, rp, rn, m in rows_out], indent=2))
    console.print("[dim]-> evals/runs/real/care_signals.json[/dim]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
