"""Draw stratified random samples of call sites with real source context, for manual labeling.

Two validation tasks a research-track reviewer will demand, both requiring human labels:

  --task detector   CONSTRUCT VALIDITY. Does the L1 AST extractor actually identify the
                    features it claims? We sample sites across every target and record
                    what the detector said, so a human can confirm or refute each call
                    from the surrounding source.

  --task risk       BUG REALITY. The headline finding is that a fraction of production
                    `re.match`/`re.search` calls use the result with no None-guard. The
                    obvious objection is that these are safe by construction -- the
                    pattern provably matches the input. So we sample the UNGUARDED sites
                    and classify each as:
                       reachable    plausible AttributeError on realistic input
                       safe         pattern provably matches, or input already validated
                       guarded_alt  protected by a check our detector did not model
                    Without this triage the headline number is an upper bound, not a
                    finding; with it, it is a measured crash risk.

Sampling is seeded (default 20260919) so the drawn sample is reproducible, and the
emitted JSONL is published as part of the artifact alongside the labels.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from rich.console import Console  # noqa: E402

console = Console()
REAL = ROOT / "evals" / "runs" / "real"
OUT = REAL / "labeling"
CONTEXT = 8


def _source_window(abs_path: str, line: int) -> tuple[list[str], int]:
    try:
        lines = Path(abs_path).read_text(errors="replace").splitlines()
    except OSError:
        return [], 0
    lo = max(0, line - 1 - CONTEXT)
    hi = min(len(lines), line + CONTEXT)
    return lines[lo:hi], lo + 1


def _emit(records: list[dict], name: str) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    p = OUT / name
    with p.open("w") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")
    return p


def _all_targets() -> list[Path]:
    return sorted(d for d in REAL.iterdir() if d.is_dir() and (d / "sites.json").exists())


def task_detector(n: int, seed: int) -> None:
    """Stratified across targets: equal share per target, so no single popular
    function dominates the construct-validity estimate."""
    dirs = _all_targets()
    if not dirs:
        console.print("[red]no mined sites yet[/red]")
        return
    per = max(1, n // len(dirs))
    rnd = random.Random(seed)
    out: list[dict] = []
    for d in dirs:
        sites = json.loads((d / "sites.json").read_text())
        if not sites:
            continue
        for s in rnd.sample(sites, min(per, len(sites))):
            window, start = _source_window(s["file_path"], s["line_number"])
            out.append({
                "sample_id": f"{d.name}#{s.get('repo','?')}#{s['line_number']}",
                "target": d.name.replace("_", ".", 1),
                "repo": s.get("repo"), "path": s.get("rel_path"),
                "line": s["line_number"],
                "detector_said": {k: v for k, v in s.items() if k in (
                    "pre_call_guards", "return_compared_to_none", "in_try_block",
                    "caught_exceptions", "inside_with_block", "return_subscripted",
                    "return_used_as_iterable", "return_attribute_accessed",
                    "return_unused", "caller_mutates_return", "arg_count",
                    "arg_types_inferred", "enclosing_function")},
                "context_start_line": start,
                "context": window,
                "LABEL_correct": None,     # human fills: true / false
                "LABEL_notes": "",
            })
    p = _emit(out, f"detector_sample_seed{seed}.jsonl")
    console.print(f"[bold]{len(out)}[/bold] sites sampled across {len(dirs)} targets -> "
                  f"{p.relative_to(ROOT)}")


def task_risk(n: int, seed: int, exclude: set[str] | None = None) -> None:
    """Sample only the sites that drive the headline claim: nullable-return targets
    where the return value IS used but NO None-guard was detected."""
    rnd = random.Random(seed)
    exclude = exclude or set()
    pool: list[dict] = []
    for d in _all_targets():
        target = d.name.replace("_", ".", 1)
        if not target.startswith("re."):
            continue
        for s in json.loads((d / "sites.json").read_text()):
            # EXACTLY the "unguarded" arm of guard_status() in
            # analyze_signal_separation.py -- the triage must interrogate the same
            # population the headline number is computed over, or it answers a
            # different question than the one under challenge.
            careful = s.get("return_compared_to_none") or s.get("in_try_block")
            reckless = (bool(s.get("return_attribute_accessed"))
                        or s.get("return_subscripted")) and not careful
            if reckless and s.get("repo") not in exclude:
                pool.append((target, s))
    if not pool:
        console.print("[yellow]no unguarded sites found[/yellow]")
        return
    sample = rnd.sample(pool, min(n, len(pool)))
    out = []
    for target, s in sample:
        window, start = _source_window(s["file_path"], s["line_number"])
        out.append({
            "sample_id": f"{target}#{s.get('repo','?')}#{s['line_number']}",
            "target": target, "repo": s.get("repo"), "path": s.get("rel_path"),
            "line": s["line_number"],
            "dereferenced_via": s.get("return_attribute_accessed"),
            "enclosing_function": s.get("enclosing_function"),
            "context_start_line": start, "context": window,
            "LABEL_class": None,        # reachable | safe | guarded_alt
            "LABEL_reason": "",
        })
    tag = f"_excl{len(exclude)}" if exclude else ""
    p = _emit(out, f"risk_sample_seed{seed}{tag}.jsonl")
    console.print(f"[bold]{len(out)}[/bold] unguarded sites sampled from a pool of "
                  f"[bold]{len(pool)}[/bold] -> {p.relative_to(ROOT)}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", choices=["detector", "risk"], required=True)
    ap.add_argument("-n", type=int, default=100)
    ap.add_argument("--seed", type=int, default=20260919)
    ap.add_argument("--exclude-repos", default="",
                    help="comma-separated repo slugs to exclude (project-idiom sensitivity)")
    a = ap.parse_args()
    excl = {x.strip() for x in a.exclude_repos.split(",") if x.strip()}
    if a.task == "detector":
        task_detector(a.n, a.seed)
    else:
        task_risk(a.n, a.seed, excl)
    return 0


if __name__ == "__main__":
    sys.exit(main())
