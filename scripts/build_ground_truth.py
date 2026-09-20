"""Build the objective ground-truth contract for every target function.

Runs the runtime oracle (src/chorus/oracle.py) over the full target list and records,
for each (target, constraint) pair, whether the constraint provably holds -- with the
probe that decided it. This file is the reference against which Chorus and every
baseline are scored, so it must be derived mechanically, not asserted.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from rich.console import Console  # noqa: E402
from rich.table import Table  # noqa: E402

from chorus.oracle import probe_target  # noqa: E402
from corpus_config import TARGETS, FACET_OF  # noqa: E402

console = Console()
OUT = ROOT / "evals" / "runs" / "real" / "ground_truth.json"


def main() -> int:
    console.rule("[bold]Chorus · objective ground-truth oracle")
    gt: dict[str, list[dict]] = {}
    stats = Counter()

    table = Table(show_header=True, header_style="bold cyan")
    for col in ("target", "facet", "constraints proven", "undetermined"):
        table.add_column(col)

    for t in TARGETS:
        results = probe_target(t)
        gt[t] = [r.__dict__ for r in results]
        proven = [r.constraint_id for r in results if r.holds is True]
        undet = [r for r in results if r.holds is None]
        stats["targets"] += 1
        stats["proven"] += len(proven)
        stats["undetermined"] += len(undet)
        if not results:
            stats["no_kit"] += 1
        table.add_row(t, FACET_OF.get(t, "-"),
                      ", ".join(proven[:4]) + ("…" if len(proven) > 4 else "") or "[dim]none[/dim]",
                      str(len(undet)) if undet else "")

    console.print(table)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(gt, indent=2))
    console.print(f"\n[bold]{stats['proven']}[/bold] constraints objectively proven across "
                  f"[bold]{stats['targets']}[/bold] targets "
                  f"({stats['undetermined']} undetermined, {stats['no_kit']} without a probe kit)")
    console.print(f"[dim]-> {OUT.relative_to(ROOT)}[/dim]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
