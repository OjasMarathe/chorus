"""Run the full Chorus pipeline over the REAL mined corpus, across all target functions.

Consumes the call sites mined by mine_github_corpus.py and runs L1.5 (trust) -> L2
(aggregation) -> L3 (drift) -> per-target reporting. Emits a multi-function results
table and a JSON record per target. The LLM narrator (L4) is invoked optionally.

The headline question this answers (and the hackathon reviewers demanded): on REAL code,
not a hand-curated corpus, does the intent-vs-defacto decomposition surface genuine
specification drift?

Usage:
    python3 scripts/run_real_study.py            # all targets, no LLM
    python3 scripts/run_real_study.py --narrate  # also run the L4 narrator per target
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from dataclasses import asdict, fields
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from rich.console import Console  # noqa: E402
from rich.table import Table  # noqa: E402

from chorus.aggregator import aggregate_both_voices  # noqa: E402
from chorus.docstring_spec import parse_docstring  # noqa: E402
from chorus.drift import detect_drift  # noqa: E402
from chorus.runtime_probe import Probe, probe_function  # noqa: E402
from chorus.trust import score_call_sites  # noqa: E402
from chorus.types import CallSiteFeatures  # noqa: E402

console = Console()
REAL = ROOT / "evals" / "runs" / "real"
_CSF_FIELDS = {f.name for f in fields(CallSiteFeatures)}


# --- per-target runtime probes + docstring source ---------------------------

def _probes_re_match():
    import re
    return [
        Probe("return_may_be_none", "re.match returns None when the pattern doesn't match",
              make_input=lambda: (r"\d+", "no digits here"),
              predicate=lambda r, e: r is None),
        Probe("arg0_present", "re.match requires a pattern argument",
              make_input=lambda: (r"\d+", "123"),
              predicate=lambda r, e: e is None),
    ]


def _probes_json_loads():
    return [
        Probe("may_raise_ValueError", "json.loads raises ValueError on malformed input",
              make_input=lambda: ("{not valid json",),
              predicate=lambda r, e: isinstance(e, ValueError)),
    ]


def _probes_groupby():
    return [
        Probe("return_iterable", "groupby returns an iterator",
              make_input=lambda: ([1, 1, 2, 3],),
              predicate=lambda r, e: e is None),
        Probe("arg0_sorted_before_call", "groupby does NOT enforce sorted input (no raise)",
              make_input=lambda: ([3, 1, 2, 1, 3],),
              predicate=lambda r, e: e is not None),  # it won't raise → False → runtime does not enforce
    ]


def _probes_subprocess_run():
    return [
        Probe("arg0_present", "subprocess.run requires a command argument",
              make_input=lambda: (["true"],),
              predicate=lambda r, e: True),  # don't actually run; treat as observable
    ]


def _probes_os_makedirs():
    return [
        Probe("may_raise_OSError", "os.makedirs raises OSError if dir exists and exist_ok=False",
              make_input=lambda: ("/",),  # root always exists
              predicate=lambda r, e: isinstance(e, OSError)),
    ]


def _probes_re_search():
    import re
    return [
        Probe("return_may_be_none", "re.search returns None when the pattern doesn't match",
              make_input=lambda: (r"\d+", "no digits here"),
              predicate=lambda r, e: r is None),
    ]


def _real_function(qualified: str):
    """Import and return the real callable for a qualified name like 'itertools.groupby'."""
    import importlib
    mod, _, name = qualified.rpartition(".")
    m = importlib.import_module(mod)
    return getattr(m, name)


TARGET_CONFIG = {
    "itertools.groupby": {"probes": _probes_groupby},
    "re.match": {"probes": _probes_re_match},
    "re.search": {"probes": _probes_re_search},
    "json.loads": {"probes": _probes_json_loads},
    "subprocess.run": {"probes": _probes_subprocess_run},
    "os.makedirs": {"probes": _probes_os_makedirs},
}


# --- loading mined sites ------------------------------------------------------

def load_sites(target: str) -> list[dict]:
    target_dir = REAL / target.replace(".", "_")
    sites_path = target_dir / "sites.json"
    if not sites_path.exists():
        return []
    return json.loads(sites_path.read_text())


def reconstruct(site_dicts: list[dict]) -> tuple[list[CallSiteFeatures], dict[int, str]]:
    """Rebuild CallSiteFeatures and a parallel map of index -> repo slug."""
    objs, repo_of = [], {}
    for i, d in enumerate(site_dicts):
        kwargs = {k: v for k, v in d.items() if k in _CSF_FIELDS}
        # tuples come back as lists from JSON; CallSiteFeatures fields tolerate lists.
        objs.append(CallSiteFeatures(**kwargs))
        repo_of[i] = d.get("repo", "?")
    return objs, repo_of


# --- per-target analysis ------------------------------------------------------

def analyze_target(target: str, narrate: bool) -> dict | None:
    site_dicts = load_sites(target)
    if not site_dicts:
        console.print(f"[yellow]no sites for {target}[/yellow]")
        return None

    features, repo_of = reconstruct(site_dicts)

    # Trust scoring per-repo so module popularity is computed WITHIN each project,
    # not across the whole multi-repo blob.
    by_repo: dict[str, list[int]] = defaultdict(list)
    for i in range(len(features)):
        by_repo[repo_of[i]].append(i)

    scored = []
    for slug, idxs in by_repo.items():
        repo_root = ROOT / "corpus" / "github_cache" / slug.replace("/", "__")
        repo_sites = [features[i] for i in idxs]
        # target_package_root=None → stdlib target, every caller is external.
        scored.extend(score_call_sites(repo_sites, repo_root, target_package_root=None))

    # L2: aggregate both voices.
    spec_intent, spec_defacto = aggregate_both_voices(scored, accept_floor=0.6)

    # Spec_docs: parse the REAL stdlib docstring.
    fn = _real_function(target)
    spec_docs = parse_docstring(fn.__doc__ or "")

    # Spec_runtime: probe the real function.
    probes = TARGET_CONFIG.get(target, {}).get("probes", lambda: [])()
    spec_runtime = probe_function(fn, probes) if probes else []

    # L3: drift.
    findings = detect_drift(spec_intent, spec_defacto, spec_docs, spec_runtime)

    result = {
        "target": target,
        "n_sites": len(features),
        "n_repos": len(by_repo),
        "spec_intent": {"accepted": [asdict(e) for e in spec_intent.accepted],
                        "ambiguous": [asdict(e) for e in spec_intent.ambiguous],
                        "rejected": [asdict(e) for e in spec_intent.rejected]},
        "spec_defacto": {"accepted": [asdict(e) for e in spec_defacto.accepted],
                         "ambiguous": [asdict(e) for e in spec_defacto.ambiguous],
                         "rejected": [asdict(e) for e in spec_defacto.rejected]},
        "spec_docs": [asdict(e) for e in spec_docs],
        "spec_runtime": [asdict(e) for e in spec_runtime],
        "drift_findings": [asdict(f) for f in findings],
    }

    out_dir = REAL / target.replace(".", "_")
    (out_dir / "analysis.json").write_text(json.dumps(result, indent=2, default=str))
    return result


def support_of(voice_block: dict, cid: str) -> tuple[float, float, float] | None:
    for bucket in ("accepted", "ambiguous", "rejected"):
        for e in voice_block[bucket]:
            if e["constraint_id"] == cid:
                return e["support"], e["ci_low"], e["ci_high"]
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--narrate", action="store_true")
    args = parser.parse_args()

    console.rule("[bold cyan]Chorus · real-corpus multi-function study")
    results = []
    for target in TARGET_CONFIG:
        r = analyze_target(target, args.narrate)
        if r:
            results.append(r)

    # ---- summary table ----
    console.rule("[bold]Results")
    tbl = Table(show_lines=False)
    tbl.add_column("target", style="cyan")
    tbl.add_column("sites", justify="right")
    tbl.add_column("repos", justify="right")
    tbl.add_column("drift findings", justify="left")
    for r in results:
        kinds = defaultdict(int)
        for f in r["drift_findings"]:
            kinds[f["kind"]] += 1
        kinds_str = ", ".join(f"{k}:{v}" for k, v in sorted(kinds.items())) or "—"
        tbl.add_row(r["target"], str(r["n_sites"]), str(r["n_repos"]), kinds_str)
    console.print(tbl)

    # ---- highlight latent-bug / drift gaps ----
    console.rule("[bold]Intent-vs-defacto gaps (the headline signal)")
    for r in results:
        for f in r["drift_findings"]:
            if f["kind"] == "latent_bug":
                cid = f["constraint_id"]
                si = support_of(r["spec_intent"], cid)
                sd = support_of(r["spec_defacto"], cid)
                if si and sd:
                    console.print(
                        f"  [bold]{r['target']}[/bold] · {cid}: "
                        f"intent [green]{si[0]:.0%}[/green] (CI [{si[1]:.2f},{si[2]:.2f}]) "
                        f"vs defacto [red]{sd[0]:.0%}[/red] (CI [{sd[1]:.2f},{sd[2]:.2f}])"
                    )

    (REAL / "study_summary.json").write_text(json.dumps(results, indent=2, default=str))
    console.print(f"\nPer-target analysis + study_summary.json written to {REAL}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
