"""End-to-end Chorus run on the itertools.groupby case study.

This is the headline demo. It walks ``corpus/groupby_case/`` (a mix of internal/test/
external/script callers), runs the full pipeline (L1 → L1.5 → L2 → L3 → L4), and prints
a Rich-formatted report + persists JSON to evals/runs/groupby/.

Usage:
    python3 scripts/run_groupby_case_study.py
"""
from __future__ import annotations

import itertools
import json
import sys
import time
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from rich.console import Console  # noqa: E402
from rich.panel import Panel       # noqa: E402
from rich.table import Table       # noqa: E402

from chorus.aggregator import aggregate_both_voices  # noqa: E402
from chorus.docstring_spec import parse_docstring    # noqa: E402
from chorus.drift import detect_drift                # noqa: E402
from chorus.harvester import harvest_corpus          # noqa: E402
from chorus.narrator import narrate_report           # noqa: E402
from chorus.runtime_probe import Probe, probe_function  # noqa: E402
from chorus.trust import score_call_sites            # noqa: E402
from chorus.types import ChorusReport                # noqa: E402


console = Console()
CORPUS = ROOT / "corpus" / "groupby_case"
OUT_DIR = ROOT / "evals" / "runs" / "groupby"


def _groupby_runtime_probes() -> list[Probe]:
    """A small probe set targeting our candidate constraints."""

    def args_sorted():
        return ([1, 1, 2, 3, 3, 3],)

    def args_unsorted():
        return ([3, 1, 2, 1, 3, 3],)

    def args_with_key():
        return ([(1, "a"), (1, "b"), (2, "c")], (lambda x: x[0]))

    def args_none():
        return (None,)

    return [
        Probe(
            constraint_id="arg0_iterable",
            description="groupby accepts an iterable as arg 0",
            make_input=args_sorted,
            predicate=lambda r, e: e is None,
        ),
        Probe(
            constraint_id="return_iterable",
            description="groupby returns an iterable",
            make_input=args_sorted,
            predicate=lambda r, e: e is None,  # if we got here without raising, list() worked
        ),
        Probe(
            constraint_id="arg0_sorted_before_call",
            description="runtime ENFORCES sorted input (raises if not)",
            make_input=args_unsorted,
            # Note: groupby does NOT raise on unsorted input — it silently produces
            # wrong groups. So this predicate evaluates to False, which is the correct
            # finding: runtime does NOT enforce the sorted-input constraint.
            predicate=lambda r, e: e is not None,
        ),
        Probe(
            constraint_id="arg1_callable",
            description="groupby accepts an optional callable key",
            make_input=args_with_key,
            predicate=lambda r, e: e is None,
        ),
        Probe(
            constraint_id="may_raise_TypeError",
            description="groupby raises TypeError on None input",
            make_input=args_none,
            predicate=lambda r, e: isinstance(e, TypeError),
        ),
    ]


def main() -> int:
    t0 = time.time()
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    console.rule("[bold cyan]Chorus end-to-end · itertools.groupby")
    console.print(f"Corpus root: {CORPUS}")
    console.print(f"Target: itertools.groupby\n")

    # --- L1: harvest call sites ---
    console.rule("[1/5] L1  Call-site harvesting")
    sites = harvest_corpus(CORPUS, "groupby")
    console.print(f"Found [bold]{len(sites)}[/bold] call sites of `groupby` across "
                  f"{len({s.file_path for s in sites})} files.")

    # --- L1.5: trust scoring ---
    console.rule("[2/5] L1.5  Caller trust scoring")
    scored = score_call_sites(sites, CORPUS, target_package_root=CORPUS / "mylib")
    intent_callers = sum(1 for s in scored if s.w_intent > 1.0)
    defacto_callers = sum(1 for s in scored if s.w_defacto > 1.0)
    test_callers = sum(1 for s in scored if s.is_test_code)
    internal_callers = sum(1 for s in scored if s.is_internal_caller)
    console.print(f"  test callers:      [bold]{test_callers}[/bold]   (higher w_intent, lower w_defacto)")
    console.print(f"  internal callers:  [bold]{internal_callers}[/bold]   (higher w_intent)")
    console.print(f"  callers with w_intent > 1.0:   [bold]{intent_callers}[/bold]")
    console.print(f"  callers with w_defacto > 1.0:  [bold]{defacto_callers}[/bold]")

    # --- L2: probabilistic aggregation ---
    console.rule("[3/5] L2  Weighted Wilson aggregation")
    spec_intent, spec_defacto = aggregate_both_voices(scored, accept_floor=0.6)
    console.print(f"  Spec_intent  accepted: {len(spec_intent.accepted)}  ambiguous: {len(spec_intent.ambiguous)}")
    console.print(f"  Spec_defacto accepted: {len(spec_defacto.accepted)}  ambiguous: {len(spec_defacto.ambiguous)}")

    def show_voice(spec, label):
        tbl = Table(title=f"Spec_{label} — accepted constraints", show_lines=False)
        tbl.add_column("constraint", style="cyan")
        tbl.add_column("support", justify="right")
        tbl.add_column("95% CI", justify="right")
        tbl.add_column("n_eff")
        for e in spec.accepted:
            tbl.add_row(e.constraint_id, f"{e.support:.0%}", f"[{e.ci_low:.2f}, {e.ci_high:.2f}]", f"{e.n_observable:.1f}")
        console.print(tbl)

    show_voice(spec_intent, "intent")
    show_voice(spec_defacto, "defacto")

    # --- Spec_docs: parse the real groupby docstring ---
    console.rule("[4/5] L3  Docstring + runtime + drift detection")
    real_doc = itertools.groupby.__doc__ or ""
    spec_docs = parse_docstring(real_doc)
    console.print(f"  Spec_docs:    {len(spec_docs)} constraints parsed from the real groupby docstring")
    for e in spec_docs:
        console.print(f"    - {e.constraint_id}: {e.description}")

    # --- Spec_runtime: probe the actual function ---
    spec_runtime = probe_function(itertools.groupby, _groupby_runtime_probes())
    rt_supporting = [e for e in spec_runtime if e.support > 0]
    console.print(f"  Spec_runtime: {len(rt_supporting)} constraints confirmed by runtime probes")
    for e in rt_supporting:
        console.print(f"    - {e.constraint_id}: {e.description}")

    # --- Drift detection ---
    findings = detect_drift(spec_intent, spec_defacto, spec_docs, spec_runtime)
    console.print(f"\n[bold magenta]{len(findings)} drift finding(s) across the four voices:[/bold magenta]")
    for f in findings:
        marker = {
            "consensus_zone": "[green]CONSENSUS[/green]",
            "stale_docs": "[yellow]STALE DOCS[/yellow]",
            "caller_misuse": "[yellow]CALLER MISUSE[/yellow]",
            "behavior_bug": "[red]BEHAVIOR BUG[/red]",
            "latent_bug": "[bold red]LATENT BUG[/bold red]",
        }.get(f.kind, f.kind)
        console.print(f"  {marker}  {f.constraint_id}  ({f.severity})")
        console.print(f"      {f.description}")
        console.print(f"      agree: {f.voices_that_agree}   disagree: {f.voices_that_disagree}")

    # --- L4: LLM narration ---
    console.rule("[5/5] L4  LLM narration (NL summary + draft Lean spec)")
    report = ChorusReport(
        target_name="groupby",
        target_module="itertools",
        target_signature="groupby(iterable, key=None)",
        n_call_sites=len(sites),
        call_sites=scored,
        spec_intent=spec_intent,
        spec_defacto=spec_defacto,
        spec_docs=spec_docs,
        spec_runtime=spec_runtime,
        drift_findings=findings,
        corpus_root=str(CORPUS),
    )
    try:
        narrate_report(report)
    except Exception as exc:
        console.print(f"[yellow]narrator skipped: {exc}[/yellow]")

    if report.nl_summary:
        console.print(Panel(report.nl_summary, title="Chorus narration", border_style="cyan"))
    if report.drafted_lean_spec:
        console.print(Panel(report.drafted_lean_spec, title="Draft Lean 4 spec", border_style="magenta"))

    report.elapsed_s = time.time() - t0
    out_json = OUT_DIR / "report.json"
    out_json.write_text(json.dumps(_to_jsonable(report), indent=2))
    console.print(f"\nFull report persisted to: {out_json}")
    console.rule(f"Done in {report.elapsed_s:.1f}s")
    return 0


def _to_jsonable(obj):
    """Recursively convert dataclasses + dicts + tuples for json.dump."""
    if hasattr(obj, "__dataclass_fields__"):
        return {k: _to_jsonable(v) for k, v in asdict(obj).items()}
    if isinstance(obj, dict):
        return {k: _to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_jsonable(x) for x in obj]
    if hasattr(obj, "isoformat"):
        return obj.isoformat()
    return obj


if __name__ == "__main__":
    sys.exit(main())
