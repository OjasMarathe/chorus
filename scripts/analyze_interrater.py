"""Inter-rater reliability for the manual triage.

The triage labels were assigned by one author who was not blind to the hypothesis. That is
a real threat: deciding whether a failure path is "reachable" or "safe by construction"
is a judgement, and a rater who knows what the paper claims can drift.

We therefore obtain an independent second rating and report Cohen's kappa. The second
rater is a language model, given ONLY the source context of the call site and the
classification rule. It is not told the annotation status of the file, the project, the
hypothesis, or the first rater's label. This is weaker evidence than two blinded human
experts, and we say so in the paper, but it is a genuine independent judgement over the
same protocol rather than a restatement of our own.

Usage: python3 scripts/analyze_interrater.py [--limit N]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from rich.console import Console  # noqa: E402
from rich.table import Table  # noqa: E402

console = Console()
BASE = ROOT / "evals" / "runs" / "real" / "labeling"

RUBRIC = """You are reviewing a Python call site that uses the result of a regular
expression match. Decide which of these describes it:

reachable  - some realistic input would make this code raise an exception here.
safe       - this code cannot raise here, for whatever reason you can see.
guarded    - the code explicitly checks the value before using it.

Judge only from the code shown. If two categories seem equally defensible, choose `safe`.

Reply with ONLY one word: reachable, safe, or guarded."""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=60)
    ap.add_argument("--sample", default="risk_sample_seed7717.jsonl")
    ap.add_argument("--rubric", default="neutral")
    a = ap.parse_args()

    from chorus.llm import complete
    model = os.environ.get("CHORUS_NARRATOR_MODEL", "groq:openai/gpt-oss-120b")
    console.print(f"[dim]second rater: {model} (blinded to hypothesis and to rater 1)[/dim]")

    rows = [json.loads(l) for l in open(BASE / a.sample)][: a.limit]
    pairs = []
    for i, r in enumerate(rows):
        if not r.get("LABEL_class"):
            continue
        ctx = "\n".join(f"{r['context_start_line']+j:>5} {l}"
                        for j, l in enumerate(r["context"]))
        prompt = (f"{RUBRIC}\n\nThe call site is on line {r['line']}.\n\n"
                  f"```python\n{ctx}\n```\n\nCategory:")
        try:
            raw = complete(model, prompt, temperature=0.0, max_tokens=400).text.lower()
        except Exception as e:
            console.print(f"[red]rater failed on {i}: {type(e).__name__}[/red]")
            continue
        m = re.search(r"\b(reachable|safe|guarded)\b", raw)
        if not m:
            continue
        # rater 1's `guarded_alt` and rater 2's `guarded` are the same category
        mine = "guarded" if r["LABEL_class"] == "guarded_alt" else r["LABEL_class"]
        pairs.append((mine, m.group(1)))

    if not pairs:
        console.print("[red]no ratings obtained[/red]")
        return 1

    cats = ["reachable", "safe", "guarded"]
    n = len(pairs)
    agree = sum(1 for x, y in pairs if x == y)
    po = agree / n
    c1, c2 = Counter(x for x, _ in pairs), Counter(y for _, y in pairs)
    pe = sum((c1[c] / n) * (c2[c] / n) for c in cats)
    kappa = (po - pe) / (1 - pe) if pe < 1 else 1.0

    t = Table(show_header=True, header_style="bold cyan")
    t.add_column("rater 1 \\ rater 2")
    for c in cats:
        t.add_column(c, justify="right")
    for c in cats:
        t.add_row(c, *[str(sum(1 for x, y in pairs if x == c and y == d)) for d in cats])
    console.print(t)

    interp = ("poor" if kappa < 0.2 else "fair" if kappa < 0.4 else
              "moderate" if kappa < 0.6 else "substantial" if kappa < 0.8 else "almost perfect")
    console.print(f"\n  n = {n} doubly-rated sites")
    console.print(f"  observed agreement  p_o = {po:.3f}")
    console.print(f"  chance agreement    p_e = {pe:.3f}")
    console.print(f"  [bold]Cohen's kappa = {kappa:.3f}[/bold]  ({interp})")

    # binary collapse: is the site a genuine defect or not?
    bp = [(("reachable" if x == "reachable" else "not"),
           ("reachable" if y == "reachable" else "not")) for x, y in pairs]
    ag2 = sum(1 for x, y in bp if x == y) / n
    b1, b2 = Counter(x for x, _ in bp), Counter(y for _, y in bp)
    pe2 = sum((b1[c] / n) * (b2[c] / n) for c in ("reachable", "not"))
    k2 = (ag2 - pe2) / (1 - pe2) if pe2 < 1 else 1.0
    console.print(f"  collapsed to reachable-vs-not: agreement {ag2:.3f}, kappa = {k2:.3f}")

    out = {"n": n, "p_o": po, "p_e": pe, "kappa": kappa, "interpretation": interp,
           "binary": {"agreement": ag2, "kappa": k2},
           "rater2_model": model, "sample": a.sample, "rubric": a.rubric,
           "confusion": {c: {d: sum(1 for x, y in pairs if x == c and y == d)
                             for d in cats} for c in cats}}
    (BASE / f"interrater_{a.rubric}.json").write_text(json.dumps(out, indent=2))
    console.print(f"[dim]-> {(BASE/'interrater.json').relative_to(ROOT)}[/dim]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
