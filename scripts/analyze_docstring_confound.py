"""Is annotation just a proxy for documentation diligence?

Section VIII of this study shows that docstrings encode most of an API's contract: an LLM
recovers 70.8% of oracle-proven constraints from them. That raises an alternative
explanation for the annotation effect. Writing annotations and writing thorough docstrings
are both markers of a careful developer. If documentation is what actually accompanies
careful call sites, annotation would merely be correlated with the real signal, and our
within-project and within-callee controls would not separate the two -- they hold the
project and the callee fixed, not the documentation habits of the file.

So we hold documentation fixed as well. Each calling file is graded by docstring coverage
(the fraction of its function definitions carrying a docstring) and split at the median.
We then estimate the annotation effect WITHIN each documentation stratum, and separately
the documentation effect within each annotation stratum. If annotation is only a proxy,
its effect should vanish once documentation is held fixed.
"""
from __future__ import annotations

import ast
import json
import statistics
import sys
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from rich.console import Console  # noqa: E402
from rich.table import Table  # noqa: E402

from chorus.stats import mantel_haenszel  # noqa: E402
from chorus.trust import _has_type_annotations  # noqa: E402
from corpus_config import TARGETS_BY_FACET  # noqa: E402

console = Console()
REAL = ROOT / "evals" / "runs" / "real"
typed = lru_cache(maxsize=None)(_has_type_annotations)


@lru_cache(maxsize=None)
def docstring_coverage(path: str) -> float | None:
    """Fraction of function definitions in the file that carry a docstring."""
    try:
        tree = ast.parse(Path(path).read_text(errors="replace"))
    except (OSError, SyntaxError, ValueError):
        return None
    total = documented = 0
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            total += 1
            documented += ast.get_docstring(n) is not None
    return documented / total if total else None


from chorus.facets import nullable_status as guard  # noqa: E402


def mh_for(rows, exposure) -> tuple:
    strata = defaultdict(lambda: [0, 0, 0, 0])
    for r in rows:
        strata[r["repo"]][(0 if exposure(r) else 2) + (0 if r["guarded"] else 1)] += 1
    return mantel_haenszel([tuple(v) for v in strata.values()])


def main() -> int:
    rows = []
    for t in TARGETS_BY_FACET["nullable_return"]:
        p = REAL / t.replace(".", "_") / "sites.json"
        if not p.exists():
            continue
        for s in json.loads(p.read_text()):
            g = guard(s)
            if g is None:
                continue
            d = docstring_coverage(s["file_path"])
            if d is None:
                continue
            rows.append({"repo": s["repo"], "guarded": g,
                         "typed": typed(s["file_path"]), "doc": d})

    med = statistics.median(r["doc"] for r in rows)
    for r in rows:
        r["well_documented"] = r["doc"] >= med
    console.rule("[bold]Annotation vs documentation as competing explanations")
    console.print(f"  {len(rows)} sites; median docstring coverage of the calling file "
                  f"= {med:.2f}\n")

    t = Table(show_header=True, header_style="bold cyan")
    for c in ("effect of", "holding fixed", "input sites", "strata", "MH n",
              "MH OR (within project)", "p"):
        t.add_column(c, justify="right" if c not in ("effect of", "holding fixed") else "left")

    out = {}
    both = mh_for(rows, lambda r: r["typed"])
    t.add_row("annotation", "project only", str(len(rows)), str(both.n_strata),
              str(both.n_total),
              f"{both.odds_ratio:.2f} [{both.ci_low:.2f}, {both.ci_high:.2f}]",
              f"{both.p:.1e}")
    out["annotation|project"] = {"or": both.odds_ratio, "ci": [both.ci_low, both.ci_high],
                                 "p": both.p, "input_n": len(rows),
                                 "mh_n": both.n_total, "n_strata": both.n_strata}

    for lab, keep in (("well-documented files", lambda r: r["well_documented"]),
                      ("poorly documented files", lambda r: not r["well_documented"])):
        sub = [r for r in rows if keep(r)]
        mh = mh_for(sub, lambda r: r["typed"])
        style = "bold green" if mh.ci_low > 1 else ""
        t.add_row("annotation", f"project + {lab}", str(len(sub)), str(mh.n_strata),
                  str(mh.n_total),
                  f"{mh.odds_ratio:.2f} [{mh.ci_low:.2f}, {mh.ci_high:.2f}]",
                  f"{mh.p:.1e}", style=style)
        out[f"annotation|{lab}"] = {"or": mh.odds_ratio, "ci": [mh.ci_low, mh.ci_high],
                                    "p": mh.p, "input_n": len(sub),
                                    "mh_n": mh.n_total, "n_strata": mh.n_strata}

    # and the reverse: does documentation predict guarding, holding annotation fixed?
    for lab, keep in (("annotated files", lambda r: r["typed"]),
                      ("unannotated files", lambda r: not r["typed"])):
        sub = [r for r in rows if keep(r)]
        mh = mh_for(sub, lambda r: r["well_documented"])
        t.add_row("documentation", f"project + {lab}", str(len(sub)), str(mh.n_strata),
                  str(mh.n_total),
                  f"{mh.odds_ratio:.2f} [{mh.ci_low:.2f}, {mh.ci_high:.2f}]",
                  f"{mh.p:.1e}")
        out[f"documentation|{lab}"] = {"or": mh.odds_ratio, "ci": [mh.ci_low, mh.ci_high],
                                       "p": mh.p, "input_n": len(sub),
                                       "mh_n": mh.n_total, "n_strata": mh.n_strata}
    console.print(t)

    (REAL / "docstring_confound.json").write_text(json.dumps(
        {"median_coverage": med, **out}, indent=2))
    console.print("[dim]-> evals/runs/real/docstring_confound.json[/dim]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
