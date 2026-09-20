"""Mine real call sites from a corpus of popular open-source Python repositories.

This replaces the hand-curated synthetic corpus (the #1 thing the hackathon reviewers
asked for). We shallow-clone a fixed list of widely-used, diverse Python projects and run
the import-aware harvester across all of them for each target function.

Usage:
    python3 scripts/mine_github_corpus.py            # clone all + harvest all targets
    python3 scripts/mine_github_corpus.py --limit 6  # clone only first 6 repos (fast validation)
    python3 scripts/mine_github_corpus.py --no-clone  # skip cloning, harvest what's cached

Outputs per-target call-site JSON to evals/runs/real/<target>/sites.json, with repo
provenance, plus a corpus manifest (which repos, commit shas, file counts).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from rich.console import Console  # noqa: E402

from chorus.harvester import TargetSpec, harvest_corpus  # noqa: E402

sys.path.insert(0, str(ROOT / "scripts"))
from corpus_config import REPOS as CFG_REPOS, TARGETS as CFG_TARGETS  # noqa: E402

console = Console()

CACHE = ROOT / "corpus" / "github_cache"
OUT = ROOT / "evals" / "runs" / "real"

# Curated corpus: popular, diverse, stdlib-heavy Python projects. Mix of web frameworks,
# CLIs, data/ML libraries, dev tools, and utilities — chosen to be representative of how
# everyday Python is written, NOT chosen to contain any particular finding.
REPOS = CFG_REPOS

# Target functions: module-qualified so matching is import-aware. Chosen because each has
# a well-known latent / under-documented specification facet, and each is common enough to
# yield many real call sites.
TARGETS = CFG_TARGETS


def clone_repos(limit: int | None, do_clone: bool) -> list[dict]:
    """Shallow-clone the corpus repos. Returns a manifest list."""
    CACHE.mkdir(parents=True, exist_ok=True)
    repos = REPOS[:limit] if limit else REPOS
    manifest = []
    for slug in repos:
        owner, name = slug.split("/")
        dest = CACHE / f"{owner}__{name}"
        if dest.exists():
            console.print(f"  [dim]cached[/dim] {slug}")
        elif do_clone:
            console.print(f"  cloning {slug} …")
            res = subprocess.run(
                ["git", "clone", "--depth", "1", "--single-branch", "--quiet",
                 f"https://github.com/{slug}.git", str(dest)],
                capture_output=True, text=True, timeout=300,
            )
            if res.returncode != 0:
                console.print(f"    [red]clone failed[/red]: {res.stderr.strip()[:120]}")
                continue
        else:
            continue

        if dest.exists():
            sha = subprocess.run(["git", "-C", str(dest), "rev-parse", "HEAD"],
                                 capture_output=True, text=True).stdout.strip()
            n_py = sum(1 for _ in dest.rglob("*.py"))
            manifest.append({"slug": slug, "dir": str(dest), "sha": sha, "py_files": n_py})
    return manifest


def harvest_all(manifest: list[dict], subset: list[str] | None = None) -> dict[str, dict]:
    """For each target, harvest call sites across all cloned repos. Returns per-target stats."""
    OUT.mkdir(parents=True, exist_ok=True)
    summary: dict[str, dict] = {}

    for target in (subset or TARGETS):
        spec = TargetSpec.parse(target)
        console.rule(f"[cyan]Harvesting {target}")
        all_sites = []
        per_repo_counts: dict[str, int] = {}
        for repo in manifest:
            repo_root = Path(repo["dir"])
            sites = harvest_corpus(repo_root, spec)
            if sites:
                per_repo_counts[repo["slug"]] = len(sites)
            for s in sites:
                d = asdict(s)
                d["repo"] = repo["slug"]
                # store a repo-relative path for readability
                d["rel_path"] = str(Path(s.file_path).relative_to(repo_root))
                all_sites.append(d)

        n = len(all_sites)
        n_repos = len(per_repo_counts)
        console.print(f"  [bold]{n}[/bold] call sites across [bold]{n_repos}[/bold] repos")
        for slug, cnt in sorted(per_repo_counts.items(), key=lambda kv: -kv[1])[:8]:
            console.print(f"    {cnt:>4}  {slug}")

        target_dir = OUT / spec.qualified.replace(".", "_")
        target_dir.mkdir(parents=True, exist_ok=True)
        (target_dir / "sites.json").write_text(json.dumps(all_sites, indent=2, default=str))
        summary[target] = {"n_sites": n, "n_repos": n_repos, "per_repo": per_repo_counts}

    return summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=None, help="only use first N repos")
    parser.add_argument("--no-clone", action="store_true", help="don't clone, use cache")
    parser.add_argument("--targets", default="",
                        help="comma-separated subset of targets to re-harvest")
    args = parser.parse_args()

    console.rule("[bold]Chorus · real-corpus mining")
    manifest = clone_repos(args.limit, do_clone=not args.no_clone)
    console.print(f"\n[bold]{len(manifest)}[/bold] repos in corpus, "
                  f"{sum(m['py_files'] for m in manifest):,} Python files total\n")

    (OUT).mkdir(parents=True, exist_ok=True)
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2))

    subset = [t.strip() for t in args.targets.split(",") if t.strip()]
    summary = harvest_all(manifest, subset or None)

    console.rule("[bold]Summary")
    total = sum(v["n_sites"] for v in summary.values())
    for target, v in summary.items():
        console.print(f"  {target:<24} {v['n_sites']:>5} sites  ({v['n_repos']} repos)")
    console.print(f"\n[bold green]{total} total real call sites mined[/bold green]")
    prev_path = OUT / "mining_summary.json"
    merged = json.loads(prev_path.read_text()) if prev_path.exists() else {}
    merged.update(summary)
    prev_path.write_text(json.dumps(merged, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
