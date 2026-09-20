"""RQ1: how accurately can each method recover a function's true contract?

Four arms, one scored constraint universe, one objective ground truth (the runtime
oracle). Every arm emits a boolean per (target, constraint) pair and is scored with the
same confusion matrix, so the comparison is apples-to-apples:

  DOCSTRING    the documentation, parsed
  LLM_DIRECT   a 70B model given the signature + docstring and asked for the contract
  CONSENSUS_U  caller consensus with all callers weighted equally  (ablation of L1.5)
  CHORUS       caller consensus with the trust-weighted voices     (the full system)

Significance: Fisher's exact test on each arm's correct/incorrect counts against
CHORUS, Benjamini-Hochberg corrected across the family of comparisons.

Usage:  python3 scripts/run_baseline_comparison.py [--no-llm]
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import os
import sys
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from rich.console import Console  # noqa: E402
from rich.table import Table  # noqa: E402

from chorus.aggregator import aggregate_voice  # noqa: E402
from chorus.baselines import (Score, docstring_baseline,  # noqa: E402
                              llm_blind_baseline, llm_direct_baseline, scored_universe)
from chorus.stats import benjamini_hochberg, cohens_h, fisher_exact, interpret_h  # noqa: E402
from chorus.trust import score_call_sites  # noqa: E402
from chorus.types import CallSiteFeatures  # noqa: E402

from run_real_study import reconstruct  # noqa: E402

console = Console()
REAL = ROOT / "evals" / "runs" / "real"
CACHE = ROOT / "corpus" / "github_cache"
ARMS = ["DOCSTRING", "LLM_DIRECT", "LLM_BLIND", "CONSENSUS_U", "CHORUS"]


def _load_sites(target: str) -> list[dict]:
    p = REAL / target.replace(".", "_") / "sites.json"
    return json.loads(p.read_text()) if p.exists() else []


def aggregate_voice_pair(scored: list, uniform_floor: bool):
    kw = {"accept_floor": 0.6}
    if uniform_floor:
        kw["existential_floor"] = 0.6
    return (aggregate_voice(scored, "intent", **kw),
            aggregate_voice(scored, "defacto", **kw))


@lru_cache(maxsize=None)
def _scored_sites(target: str) -> tuple:
    """L1.5 trust scoring for one target, computed once and shared by both consensus
    arms (the weighted system and its unweighted ablation differ only in the weights,
    so scoring twice would double the cost for no benefit)."""
    site_dicts = _load_sites(target)
    if not site_dicts:
        return ()
    features, repo_of = reconstruct(site_dicts)
    by_repo: dict[str, list[int]] = defaultdict(list)
    for i in range(len(features)):
        by_repo[repo_of[i]].append(i)
    scored = []
    for slug, idxs in by_repo.items():
        repo_root = CACHE / slug.replace("/", "__")
        scored.extend(score_call_sites([features[i] for i in idxs], repo_root,
                                      target_package_root=None))
    return tuple(scored)


def _consensus_predictions(target: str, universe: list[str], weighted: bool,
                           uniform_floor: bool = False) -> dict[str, bool]:
    """Run L2 and report which constraints the defacto voice ACCEPTS.

    The defacto voice is the right predictor for the recovery question: it is the
    ecosystem's collective belief about the contract. `weighted=False` sets every
    caller weight to 1.0, which is exactly the L1.5 ablation.
    """
    scored = list(_scored_sites(target))
    if not scored:
        return {}
    if not weighted:
        scored = [dataclasses.replace(s, w_intent=1.0, w_defacto=1.0) for s in scored]
    # existential_floor=0.6 collapses the two modes into one majority rule (the ablation)
    _, defacto = aggregate_voice_pair(scored, uniform_floor)
    accepted = {e.constraint_id for e in defacto.accepted}
    return {c: (c in accepted) for c in universe}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-llm", action="store_true", help="skip the LLM_DIRECT arm")
    ap.add_argument("--uniform-floor", action="store_true",
                    help="ablation: use the majority floor for EVERY constraint, including "
                         "existential ones, instead of mode-aware floors")
    ap.add_argument("--tag", default="", help="suffix for the output filename")
    args = ap.parse_args()

    gt_path = REAL / "ground_truth.json"
    if not gt_path.exists():
        console.print("[red]run scripts/build_ground_truth.py first[/red]")
        return 1
    gt = json.loads(gt_path.read_text())

    llm_complete = None
    if not args.no_llm:
        from chorus.llm import complete
        model_id = os.environ.get("CHORUS_NARRATOR_MODEL", "groq:llama-3.3-70b-versatile")
        llm_complete = lambda p: complete(model_id, p, temperature=0.0).text  # noqa: E731
        console.print(f"[dim]LLM_DIRECT arm using {model_id}[/dim]")

    scores = {a: Score(a) for a in ARMS}
    per_target: dict[str, dict] = {}
    n_judgements = 0
    skipped_no_sites = []

    for target, results in gt.items():
        uni = scored_universe(results)
        if not uni:
            continue
        universe = list(uni)

        preds: dict[str, dict[str, bool]] = {}
        preds["DOCSTRING"] = docstring_baseline(target, universe)
        preds["LLM_DIRECT"] = (llm_direct_baseline(target, universe, llm_complete)
                               if llm_complete else {c: False for c in universe})
        preds["LLM_BLIND"] = (llm_blind_baseline(target, universe, llm_complete)
                              if llm_complete else {c: False for c in universe})
        preds["CONSENSUS_U"] = _consensus_predictions(target, universe, weighted=False,
                                                      uniform_floor=args.uniform_floor)
        preds["CHORUS"] = _consensus_predictions(target, universe, weighted=True,
                                                 uniform_floor=args.uniform_floor)

        if not preds["CHORUS"]:
            # No mined call sites for this target: the consensus arms cannot speak.
            # Excluding the target entirely would flatter them, so we record the
            # abstention as all-False predictions and count it.
            skipped_no_sites.append(target)
            preds["CONSENSUS_U"] = {c: False for c in universe}
            preds["CHORUS"] = {c: False for c in universe}

        for c, actual in uni.items():
            n_judgements += 1
            for arm in ARMS:
                scores[arm].add(preds[arm].get(c, False), actual)
        per_target[target] = {"universe": uni,
                              "predictions": {a: preds[a] for a in ARMS}}

    # ---- results table ----
    console.rule("[bold]RQ1 · contract recovery vs objective ground truth")
    t = Table(show_header=True, header_style="bold cyan")
    for col in ("arm", "P", "R", "F1", "Acc", "TP", "FP", "FN", "TN"):
        t.add_column(col, justify="right" if col != "arm" else "left")
    for a in ARMS:
        s = scores[a]
        style = "bold green" if a == "CHORUS" else ""
        t.add_row(a, f"{s.precision:.3f}", f"{s.recall:.3f}", f"{s.f1:.3f}",
                  f"{s.accuracy:.3f}", str(s.tp), str(s.fp), str(s.fn), str(s.tn),
                  style=style)
    console.print(t)

    # ---- significance vs CHORUS (accuracy: correct vs incorrect) ----
    ch = scores["CHORUS"]
    ch_ok, ch_bad = ch.tp + ch.tn, ch.fp + ch.fn
    pvals, detail = {}, {}
    for a in ARMS:
        if a == "CHORUS":
            continue
        s = scores[a]
        ok, bad = s.tp + s.tn, s.fp + s.fn
        p = fisher_exact(ch_ok, ch_bad, ok, bad)
        h = cohens_h(ch.accuracy, s.accuracy)
        pvals[f"CHORUS vs {a}"] = p
        detail[f"CHORUS vs {a}"] = (ch.accuracy - s.accuracy, h)

    console.rule("[bold]Significance (Fisher's exact, Benjamini-Hochberg corrected)")
    t2 = Table(show_header=True, header_style="bold cyan")
    for col in ("comparison", "Δaccuracy", "p", "q (FDR)", "Cohen's h", "significant"):
        t2.add_column(col)
    for r in benjamini_hochberg(pvals):
        d, h = detail[r.label]
        t2.add_row(r.label, f"{d:+.3f}", f"{r.p:.2e}", f"{r.q:.2e}",
                   f"{h:.3f} ({interpret_h(h)})",
                   "[bold green]yes[/bold green]" if r.significant else "no")
    console.print(t2)

    if skipped_no_sites:
        console.print(f"\n[yellow]{len(skipped_no_sites)} target(s) had no mined call sites; "
                      f"consensus arms abstained (counted as negatives): "
                      f"{', '.join(skipped_no_sites)}[/yellow]")
    console.print(f"\n[bold]{n_judgements}[/bold] (target, constraint) judgements "
                  f"over [bold]{len(per_target)}[/bold] targets")

    out = REAL / f"baseline_comparison{args.tag}.json"
    out.write_text(json.dumps({
        "n_judgements": n_judgements,
        "scores": {a: {"precision": scores[a].precision, "recall": scores[a].recall,
                       "f1": scores[a].f1, "accuracy": scores[a].accuracy,
                       **{k: getattr(scores[a], k) for k in ("tp", "fp", "fn", "tn")}}
                   for a in ARMS},
        "significance": {r.label: {"p": r.p, "q": r.q, "significant": r.significant,
                                   "delta_accuracy": detail[r.label][0],
                                   "cohens_h": detail[r.label][1]}
                         for r in benjamini_hochberg(pvals)},
        "abstained_targets": skipped_no_sites,
        "per_target": per_target,
    }, indent=2))
    console.print(f"[dim]-> {out.relative_to(ROOT)}[/dim]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
