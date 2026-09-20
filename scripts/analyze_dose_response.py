"""Does MORE type annotation predict MORE contract-respecting behaviour?

A binary typed/untyped split establishes an association. A dose-response gradient is
stronger evidence, and is one of the classic criteria for taking an observational
association seriously: a spurious association produced by some third factor has no
particular reason to increase monotonically with the DEGREE of the exposure.

So we grade each caller file by annotation density -- the fraction of its function
definitions that carry any annotation -- bin the sites into quartiles of that density,
and report the guard rate per bin. We also report the Cochran-Armitage trend test, which
tests specifically for a monotone trend across ordered bins rather than for any
difference among them.

To keep the project confound out, the trend is computed WITHIN projects: each project
contributes its own bin counts, and we pool.
"""
from __future__ import annotations

import ast
import json
import math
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
from chorus.stats import _chi2_sf_1df  # noqa: E402
from corpus_config import TARGETS_BY_FACET  # noqa: E402

console = Console()
REAL = ROOT / "evals" / "runs" / "real"


@lru_cache(maxsize=None)
def annotation_density(path: str) -> float | None:
    """Fraction of function definitions in the file carrying any annotation."""
    try:
        tree = ast.parse(Path(path).read_text(errors="replace"))
    except (OSError, SyntaxError, ValueError):
        return None
    total = annotated = 0
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            total += 1
            has = n.returns is not None or any(
                a.annotation is not None
                for a in list(n.args.args) + list(n.args.kwonlyargs) + list(n.args.posonlyargs))
            annotated += bool(has)
    return annotated / total if total else None


def cochran_armitage(bins: list[tuple[int, int]], scores: list[float]) -> tuple[float, float]:
    """Trend test across ordered bins. bins = [(successes, n), ...]."""
    N = sum(n for _, n in bins)
    S = sum(s for s, _ in bins)
    if N == 0 or S == 0 or S == N:
        return 0.0, 1.0
    p = S / N
    t_mean = sum(scores[i] * bins[i][1] for i in range(len(bins))) / N
    num = sum((bins[i][0] - bins[i][1] * p) * (scores[i] - t_mean) for i in range(len(bins)))
    var = p * (1 - p) * sum(bins[i][1] * (scores[i] - t_mean) ** 2 for i in range(len(bins)))
    if var <= 0:
        return 0.0, 1.0
    z2 = num * num / var
    return z2, _chi2_sf_1df(z2)


from chorus.facets import nullable_status as guard_status  # noqa: E402


def main() -> int:
    rows = []
    for t in TARGETS_BY_FACET.get("nullable_return", []):
        p = REAL / t.replace(".", "_") / "sites.json"
        if not p.exists():
            continue
        for s in json.loads(p.read_text()):
            g = guard_status(s)
            if g is None:
                continue
            d = annotation_density(s["file_path"])
            if d is None:
                continue
            rows.append({"repo": s["repo"], "guarded": g, "density": d})

    console.rule("[bold]Dose-response: annotation density vs guard rate")
    EDGES = [(0.0, 0.0), (0.0, 0.34), (0.34, 0.67), (0.67, 1.01)]
    NAMES = ["none (0%)", "low (0-33%)", "medium (34-66%)", "high (67-100%)"]
    SCORES = [0.0, 1.0, 2.0, 3.0]

    def bin_of(d: float) -> int:
        if d == 0.0:
            return 0
        for i, (lo, hi) in enumerate(EDGES):
            if i == 0:
                continue
            if lo < d < hi or (i == 3 and d >= lo):
                return i
        return 3

    overall = [[0, 0] for _ in range(4)]
    per_repo = defaultdict(lambda: [[0, 0] for _ in range(4)])
    for r in rows:
        b = bin_of(r["density"])
        overall[b][1] += 1
        overall[b][0] += r["guarded"]
        per_repo[r["repo"]][b][1] += 1
        per_repo[r["repo"]][b][0] += r["guarded"]

    t = Table(show_header=True, header_style="bold cyan")
    for c in ("annotation density of the caller's file", "sites", "guard rate", "95% CI"):
        t.add_column(c, justify="right" if c != "annotation density of the caller's file" else "left")
    for i, name in enumerate(NAMES):
        s, n = overall[i]
        if n == 0:
            continue
        lo, hi = wilson_ci(s / n, n)
        t.add_row(name, str(n), f"{s/n:.1%}", f"[{lo:.2f}, {hi:.2f}]")
    console.print(t)

    z2, p = cochran_armitage([(s, n) for s, n in overall if n > 0],
                             [SCORES[i] for i, (s, n) in enumerate(overall) if n > 0])
    console.print(f"\n  Cochran-Armitage trend (pooled):   chi2 = {z2:.1f}, p = {p:.2e}")

    # within-project trend: pool the per-project trend statistics
    z2w = pw = 0.0
    contribs = []
    for repo, bins in per_repo.items():
        used = [(s, n) for s, n in bins if n > 0]
        if len(used) < 2 or sum(n for _, n in used) < 30:
            continue
        sc = [SCORES[i] for i, (s, n) in enumerate(bins) if n > 0]
        zz, pp = cochran_armitage(used, sc)
        contribs.append((repo, zz, pp, sum(n for _, n in used)))
    # Stouffer-style pooling of independent one-df trend statistics
    if contribs:
        z_sum = sum(math.copysign(math.sqrt(z), 1.0) for _, z, _, _ in contribs)
        z_pooled = z_sum / math.sqrt(len(contribs))
        console.print(f"  projects with a testable gradient: {len(contribs)}")
        console.print(f"  pooled within-project trend:       z = {z_pooled:.2f}, "
                      f"p = {math.erfc(z_pooled/math.sqrt(2))/1:.2e}")
        console.print("\n  strongest within-project gradients:")
        for repo, zz, pp, n in sorted(contribs, key=lambda c: -c[1])[:6]:
            console.print(f"    {repo:<34} chi2={zz:6.1f}  p={pp:.1e}  n={n}")

    (REAL / "dose_response.json").write_text(json.dumps({
        "bins": [{"name": NAMES[i], "guarded": overall[i][0], "n": overall[i][1]}
                 for i in range(4)],
        "trend_chi2": z2, "trend_p": p,
        "per_project": [{"repo": r, "chi2": z, "p": pp, "n": n} for r, z, pp, n in contribs],
    }, indent=2))
    console.print("[dim]-> evals/runs/real/dose_response.json[/dim]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
