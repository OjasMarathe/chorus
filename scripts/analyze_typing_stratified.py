"""Is the typing-vs-guarding association real, or a between-project artifact?

Our pooled result says annotated callers guard far more often than unannotated ones. But
this study also found that two projects contribute most of the flagged sites, and those
projects are largely unannotated. A pooled 2x2 table cannot tell a real within-project
association apart from Simpson's paradox: if untyped projects simply differ from typed
projects in some other way, the pooled table reports an association that holds between
projects and inside none of them.

So we stratify. For every project we build the 2x2 table of (annotated?) x (guarded?)
and pool the WITHIN-project association with Mantel-Haenszel. If the stratified odds
ratio stays well above 1 with a CI excluding 1, the association survives the project
confound. If it collapses toward 1, the pooled finding was an artifact and we say so.

We run the same test stratified by (project, target) to additionally rule out the
possibility that the effect is really about which functions annotated code calls.

Usage: python3 scripts/analyze_typing_stratified.py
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

from chorus.aggregator import wilson_ci  # noqa: E402
from chorus.stats import fisher_exact, mantel_haenszel  # noqa: E402
from chorus.trust import _has_type_annotations  # noqa: E402
from corpus_config import FACET_OF  # noqa: E402

console = Console()
REAL = ROOT / "evals" / "runs" / "real"

typed_cached = lru_cache(maxsize=None)(_has_type_annotations)


from chorus.facets import nullable_status  # noqa: E402


def guard_status(s: dict) -> str | None:
    """Delegates to the shared predicate (src/chorus/facets.py)."""
    v = nullable_status(s)
    return None if v is None else ("guarded" if v else "unguarded")


def collect(targets: list[str]) -> list[dict]:
    out = []
    for t in targets:
        p = REAL / t.replace(".", "_") / "sites.json"
        if not p.exists():
            continue
        for s in json.loads(p.read_text()):
            g = guard_status(s)
            if g is None:
                continue
            out.append({"repo": s["repo"], "target": t, "guarded": g == "guarded",
                        "typed": typed_cached(s["file_path"])})
    return out


def tabulate(rows: list[dict], key) -> list[tuple[int, int, int, int]]:
    """(typed&guarded, typed&unguarded, untyped&guarded, untyped&unguarded) per stratum."""
    strata: dict = defaultdict(lambda: [0, 0, 0, 0])
    for r in rows:
        cell = (0 if r["typed"] else 2) + (0 if r["guarded"] else 1)
        strata[key(r)][cell] += 1
    return [tuple(v) for v in strata.values()], strata


def report(name: str, rows: list[dict]) -> dict:
    if not rows:
        console.print(f"[dim]{name}: no data[/dim]")
        return {}
    ty = [r for r in rows if r["typed"]]
    un = [r for r in rows if not r["typed"]]
    gt, gu = sum(r["guarded"] for r in ty), sum(r["guarded"] for r in un)
    console.rule(f"[bold]{name}")

    t = Table(show_header=True, header_style="bold cyan")
    for c in ("analysis", "estimate", "95% CI", "p", "verdict"):
        t.add_column(c)

    if ty and un:
        pt, pu = gt / len(ty), gu / len(un)
        lo1, hi1 = wilson_ci(pt, len(ty))
        lo2, hi2 = wilson_ci(pu, len(un))
        pooled_p = fisher_exact(gt, len(ty) - gt, gu, len(un) - gu)
        t.add_row("POOLED  annotated guard rate", f"{pt:.1%} (n={len(ty)})",
                  f"[{lo1:.2f}, {hi1:.2f}]", "", "")
        t.add_row("POOLED  unannotated guard rate", f"{pu:.1%} (n={len(un)})",
                  f"[{lo2:.2f}, {hi2:.2f}]", "", "")
        pooled_or = ((gt / max(len(ty) - gt, 1)) / max(gu / max(len(un) - gu, 1), 1e-9))
        t.add_row("POOLED  odds ratio", f"{pooled_or:.2f}", "—", f"{pooled_p:.2e}",
                  "[yellow]confounded?[/]")
    else:
        pooled_or, pooled_p = float("nan"), 1.0

    out = {"pooled_or": pooled_or, "pooled_p": pooled_p,
           "n_typed": len(ty), "n_untyped": len(un)}

    for label, keyfn in (("by project", lambda r: r["repo"]),
                         ("by project x target", lambda r: (r["repo"], r["target"]))):
        tables, _ = tabulate(rows, keyfn)
        mh = mantel_haenszel(tables)
        surv = (mh.ci_low > 1.0)
        t.add_row(f"STRATIFIED {label} (Mantel-Haenszel)",
                  f"OR = {mh.odds_ratio:.2f}",
                  f"[{mh.ci_low:.2f}, {mh.ci_high:.2f}]",
                  f"{mh.p:.2e}",
                  "[bold green]survives[/]" if surv else "[bold red]collapses[/]")
        out[label] = {"or": mh.odds_ratio, "ci": [mh.ci_low, mh.ci_high],
                      "p": mh.p, "n_strata": mh.n_strata, "n": mh.n_total}
    console.print(t)
    return out


def main() -> int:
    results = {}
    re_targets = ["re.match", "re.search", "re.fullmatch"]
    rows_re = collect(re_targets)
    results["re_family"] = report("Typing vs guarding — re.match/search/fullmatch", rows_re)

    # Does it hold beyond the re.* family? Every nullable-return target.
    nullable = [t for t, f in FACET_OF.items() if f == "nullable_return"]
    rows_all = collect(nullable)
    results["nullable_facet"] = report(
        f"Typing vs guarding — all {len(nullable)} nullable-return targets", rows_all)

    # Excluding the two dominant projects, to show the effect is not carried by them.
    rows_excl = [r for r in rows_all
                 if r["repo"] not in ("ytdl-org/youtube-dl", "yt-dlp/yt-dlp")]
    results["excl_ytdl"] = report(
        "Typing vs guarding — nullable-return, youtube-dl/yt-dlp excluded", rows_excl)

    (REAL / "typing_stratified.json").write_text(json.dumps(results, indent=2))
    console.print(f"[dim]-> evals/runs/real/typing_stratified.json[/dim]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
