"""Is the annotation effect really a type checker coercing developers?

If annotated callers guard more because a checker in CI rejects unguarded Optional
dereferences, then the association should be concentrated in projects that actually run a
checker in CI, and largely absent where nothing enforces anything. That is a testable
prediction, and the configuration needed to test it is in the repositories themselves.

We split projects by whether a checker runs in CI (scripts/mine_ci_typecheck.py) and
estimate the within-project annotation effect separately in each half. A coercion
explanation predicts a large odds ratio among enforced projects and roughly 1 among
unenforced ones. A developer-practice explanation predicts the effect in both.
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
from chorus.stats import mantel_haenszel  # noqa: E402
from chorus.trust import _has_type_annotations  # noqa: E402
from corpus_config import TARGETS_BY_FACET  # noqa: E402

console = Console()
REAL = ROOT / "evals" / "runs" / "real"
typed = lru_cache(maxsize=None)(_has_type_annotations)


from chorus.facets import nullable_status as guard  # noqa: E402


def main() -> int:
    ci = json.loads((REAL / "ci_typecheck.json").read_text())
    rows = []
    for t in TARGETS_BY_FACET["nullable_return"]:
        p = REAL / t.replace(".", "_") / "sites.json"
        if not p.exists():
            continue
        for s in json.loads(p.read_text()):
            g = guard(s)
            if g is None:
                continue
            cfg = ci.get(s["repo"], {})
            rows.append({"repo": s["repo"], "guarded": g,
                         "typed": typed(s["file_path"]),
                         "ci": bool(cfg.get("ci_enforced")),
                         "strict": bool(cfg.get("strict"))})

    console.rule("[bold]Is the annotation effect type-checker coercion?")
    t = Table(show_header=True, header_style="bold cyan")
    for c in ("project stratum", "proj. with sites", "informative strata", "sites",
              "MH n", "annot. guard", "unannot. guard", "MH OR", "p"):
        t.add_column(c, justify="right" if c != "project stratum" else "left")

    out = {}
    for label, keep in (("checker runs in CI", lambda r: r["ci"]),
                        ("no checker in CI", lambda r: not r["ci"]),
                        ("strict mode configured", lambda r: r["strict"]),
                        ("no strict mode", lambda r: not r["strict"])):
        sub = [r for r in rows if keep(r)]
        if len(sub) < 60:
            continue
        strata = defaultdict(lambda: [0, 0, 0, 0])
        for r in sub:
            strata[r["repo"]][(0 if r["typed"] else 2) + (0 if r["guarded"] else 1)] += 1
        mh = mantel_haenszel([tuple(v) for v in strata.values()])
        ty = [r for r in sub if r["typed"]]
        un = [r for r in sub if not r["typed"]]
        gt = sum(r["guarded"] for r in ty) / len(ty) if ty else float("nan")
        gu = sum(r["guarded"] for r in un) / len(un) if un else float("nan")
        style = "bold green" if label == "no checker in CI" else ""
        t.add_row(label, str(len({r['repo'] for r in sub})), str(mh.n_strata),
                  str(len(sub)), str(mh.n_total),
                  f"{gt:.1%} (n={len(ty)})", f"{gu:.1%} (n={len(un)})",
                  f"{mh.odds_ratio:.2f} [{mh.ci_low:.2f}, {mh.ci_high:.2f}]",
                  f"{mh.p:.1e}", style=style)
        out[label] = {"or": mh.odds_ratio, "ci": [mh.ci_low, mh.ci_high], "p": mh.p,
                      "input_n": len(sub), "mh_n": mh.n_total,
                      "projects_with_sites": len({r['repo'] for r in sub}),
                      "n_strata": mh.n_strata,
                      "annotated_rate": gt, "unannotated_rate": gu}
    console.print(t)

    a, b = out.get("checker runs in CI"), out.get("no checker in CI")
    if a and b:
        console.print()
        if b["ci"][0] > 1.0:
            console.print("  [bold green]The effect is present where NOTHING enforces it"
                          f" (OR={b['or']:.2f}, CI excludes 1).[/]")
            console.print("  A type checker cannot be the mechanism in those projects.")
        else:
            console.print(f"  [yellow]Unenforced stratum: OR={b['or']:.2f} "
                          f"[{b['ci'][0]:.2f},{b['ci'][1]:.2f}] — does not exclude 1.[/]")
    (REAL / "ci_enforcement.json").write_text(json.dumps(out, indent=2))
    console.print(f"[dim]-> evals/runs/real/ci_enforcement.json[/dim]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
