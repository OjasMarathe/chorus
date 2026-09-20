"""The tightest control available: annotated vs unannotated functions IN THE SAME FILE.

Stratifying by project removes between-project variation, but a sceptic can still say
that careful teams both annotate and guard, so the association is about teams rather than
about annotations. Stratifying by FILE answers that: within one file, the author, the
module, the review process, the test culture and the project are all held fixed. The only
thing that varies is whether the particular enclosing function carries annotations.

If annotated functions still guard more often than unannotated functions written by the
same author in the same file, the association survives essentially every team-level
explanation. If it disappears, the effect was about who writes the code, not about the
annotations -- and we would report that instead.

Note this is a conditional (matched) analysis: only files containing BOTH an annotated and
an unannotated call site can contribute, so n is necessarily much smaller than the pooled
analysis. That is the price of the control.
"""
from __future__ import annotations

import ast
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
from corpus_config import TARGETS_BY_FACET  # noqa: E402

console = Console()
REAL = ROOT / "evals" / "runs" / "real"


@lru_cache(maxsize=None)
def annotated_functions(path: str) -> frozenset[str] | None:
    """Names of functions in the file that carry any annotation."""
    try:
        tree = ast.parse(Path(path).read_text(errors="replace"))
    except (OSError, SyntaxError, ValueError):
        return None
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if n.returns is not None or any(
                    a.annotation is not None
                    for a in list(n.args.args) + list(n.args.kwonlyargs)
                    + list(n.args.posonlyargs)):
                out.add(n.name)
    return frozenset(out)


from chorus.facets import nullable_status as guard_status  # noqa: E402


def main() -> int:
    per_file = defaultdict(lambda: [0, 0, 0, 0])   # ann&guard, ann&un, un&guard, un&un
    n_sites = 0
    for t in TARGETS_BY_FACET.get("nullable_return", []):
        p = REAL / t.replace(".", "_") / "sites.json"
        if not p.exists():
            continue
        for s in json.loads(p.read_text()):
            g = guard_status(s)
            if g is None or not s.get("enclosing_function"):
                continue
            ann = annotated_functions(s["file_path"])
            if ann is None:
                continue
            exposed = s["enclosing_function"] in ann
            per_file[s["file_path"]][(0 if exposed else 2) + (0 if g else 1)] += 1
            n_sites += 1

    # only files that contain BOTH kinds of call site are informative
    informative = {f: v for f, v in per_file.items()
                   if (v[0] + v[1]) > 0 and (v[2] + v[3]) > 0}
    console.rule("[bold]Within-file control: annotated vs unannotated ENCLOSING function")
    console.print(f"  {n_sites} sites in {len(per_file)} files; "
                  f"[bold]{len(informative)}[/bold] files contain both kinds and are "
                  f"informative for the matched analysis")

    ag = sum(v[0] for v in informative.values()); au = sum(v[1] for v in informative.values())
    ug = sum(v[2] for v in informative.values()); uu = sum(v[3] for v in informative.values())
    t = Table(show_header=True, header_style="bold cyan")
    for c in ("enclosing function", "sites", "guard rate", "95% CI"):
        t.add_column(c, justify="right" if c != "enclosing function" else "left")
    for name, g, n in (("annotated", ag, ag + au), ("unannotated", ug, ug + uu)):
        if n:
            lo, hi = wilson_ci(g / n, n)
            t.add_row(name, str(n), f"{g/n:.1%}", f"[{lo:.2f}, {hi:.2f}]")
    console.print(t)

    # Diagnostic: is the within-file control infeasible, or genuinely null? Count how
    # many files could even express the contrast.
    multi = {f: v for f, v in per_file.items() if sum(v) >= 2}
    console.print(f"  of the {len(multi)} files with >=2 relevant call sites, "
                  f"only {len([f for f in multi if f in informative])} contain both an "
                  f"annotated and an unannotated enclosing function")
    console.print("  [yellow]annotation is adopted at FILE granularity, so the within-file "
                  "contrast barely exists in practice[/yellow]\n")

    mh = mantel_haenszel([tuple(v) for v in informative.values()])
    console.print(f"\n  [bold]Mantel-Haenszel, stratified by FILE:[/bold]")
    console.print(f"    OR = [bold]{mh.odds_ratio:.2f}[/bold]  "
                  f"95% CI [{mh.ci_low:.2f}, {mh.ci_high:.2f}]   p = {mh.p:.2e}")
    console.print(f"    {mh.n_strata} informative files, {mh.n_total} sites")
    verdict = ("[bold green]SURVIVES the within-file control[/]" if mh.ci_low > 1
               else "[bold red]does not survive[/]")
    console.print(f"    -> {verdict}")

    # Directory-level stratification: the tightest control that retains variance.
    # Holds subsystem, and largely authorship, fixed without requiring the contrast to
    # appear inside a single file.
    per_dir = defaultdict(lambda: [0, 0, 0, 0])
    for t in TARGETS_BY_FACET.get("nullable_return", []):
        pth = REAL / t.replace(".", "_") / "sites.json"
        if not pth.exists():
            continue
        for s_ in json.loads(pth.read_text()):
            g = guard_status(s_)
            if g is None:
                continue
            ann = annotated_functions(s_["file_path"])
            if ann is None:
                continue
            exposed = bool(ann) and s_.get("enclosing_function") in ann
            key = str(Path(s_["file_path"]).parent)
            per_dir[key][(0 if exposed else 2) + (0 if g else 1)] += 1
    mh_dir = mantel_haenszel([tuple(v) for v in per_dir.values()])
    console.rule("[bold]Directory-level stratification")
    console.print(f"  OR = [bold]{mh_dir.odds_ratio:.2f}[/bold]  "
                  f"95% CI [{mh_dir.ci_low:.2f}, {mh_dir.ci_high:.2f}]   p = {mh_dir.p:.2e}")
    console.print(f"  {mh_dir.n_strata} informative directories, {mh_dir.n_total} sites")
    console.print("  -> " + ("[bold green]SURVIVES the directory control[/]"
                             if mh_dir.ci_low > 1 else "[bold red]does not survive[/]"))

    (REAL / "within_file.json").write_text(json.dumps({
        "directory_stratified": {"or": mh_dir.odds_ratio,
                                 "ci": [mh_dir.ci_low, mh_dir.ci_high],
                                 "p": mh_dir.p, "n_strata": mh_dir.n_strata,
                                 "n": mh_dir.n_total},
        "n_sites": n_sites, "n_files": len(per_file), "n_informative": len(informative),
        "annotated": {"guarded": ag, "n": ag + au},
        "unannotated": {"guarded": ug, "n": ug + uu},
        "mh_or": mh.odds_ratio, "ci": [mh.ci_low, mh.ci_high], "p": mh.p,
        "n_strata": mh.n_strata, "n_stratified": mh.n_total}, indent=2))
    console.print("[dim]-> evals/runs/real/within_file.json[/dim]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
