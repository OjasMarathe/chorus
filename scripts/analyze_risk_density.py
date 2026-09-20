"""How much more latent crash risk does unannotated code actually carry?

Two measured quantities combine into the number a maintainer can act on:

  guard rate       how often a caller checks a nullable result   (from 2,561 call sites)
  reachable rate   how often an UNGUARDED site is a genuine crash (from the hand triage)

Latent crashes per 100 relevant call sites = (1 - guard rate) x reachable rate.

We estimate the two rates separately for annotated and unannotated callers and propagate
the uncertainty by Monte Carlo over Beta posteriors, rather than multiplying point
estimates and quoting a single number with no interval. The reachable rates are taken
from the youtube-dl-excluded triage, because that project's framework idiom would
otherwise deflate the unannotated arm specifically -- exactly the confound this study
warns about.
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from rich.console import Console  # noqa: E402
from rich.table import Table  # noqa: E402

console = Console()
REAL = ROOT / "evals" / "runs" / "real"

# measured inputs
GUARD = {"annotated": (827, 895), "unannotated": (1141, 1666)}     # (guarded, n)
REACH = {"annotated": (16, 21), "unannotated": (38, 55)}           # (reachable, n), excl. ytdl


def mc(guarded: int, n_g: int, reach: int, n_r: int, seed: int,
       draws: int = 200_000) -> tuple:
    """Return (mean, lo, hi, raw_draws). raw_draws stays in SAMPLING ORDER.

    The draw order matters. To get the ratio between two arms we divide the arms
    draw-by-draw, and those draws must be independent samples. Sorting each arm first and
    then dividing elementwise would pair the k-th quantile of one arm with the k-th
    quantile of the other -- a perfectly comonotonic coupling that cancels most of the
    variance and yields a far narrower interval than the data support.
    """
    rnd = random.Random(seed)
    out = []
    for _ in range(draws):
        g = rnd.betavariate(guarded + 0.5, n_g - guarded + 0.5)       # Jeffreys prior
        r = rnd.betavariate(reach + 0.5, n_r - reach + 0.5)
        out.append((1 - g) * r * 100)
    srt = sorted(out)
    return (sum(out) / len(out), srt[int(0.025 * draws)], srt[int(0.975 * draws)], out)


def main() -> int:
    console.rule("[bold]Latent crashes per 100 relevant call sites")
    res = {}
    samples = {}
    t = Table(show_header=True, header_style="bold cyan")
    for c in ("caller", "guard rate", "reachable | unguarded", "latent crashes / 100 sites",
              "95% credible interval"):
        t.add_column(c, justify="right" if c != "caller" else "left")
    for arm in ("annotated", "unannotated"):
        g, ng = GUARD[arm]
        r, nr = REACH[arm]
        mean, lo, hi, draws = mc(g, ng, r, nr,
                                 seed=20260919 if arm == "annotated" else 7717)
        samples[arm] = draws
        res[arm] = {"guard_rate": g / ng, "reachable_rate": r / nr,
                    "density": mean, "ci": [lo, hi]}
        t.add_row(arm, f"{g/ng:.1%}  (n={ng})", f"{r/nr:.1%}  (n={nr})",
                  f"[bold]{mean:.1f}[/bold]", f"[{lo:.1f}, {hi:.1f}]")
    console.print(t)

    a, u = samples["annotated"], samples["unannotated"]
    # independent draws, divided pairwise, THEN sorted
    ratios = sorted(u[i] / a[i] for i in range(min(len(a), len(u))) if a[i] > 0)
    rm = ratios[len(ratios) // 2]
    rlo, rhi = ratios[int(0.025 * len(ratios))], ratios[int(0.975 * len(ratios))]
    p_gt1 = sum(1 for x in ratios if x > 1) / len(ratios)
    console.print(f"\n  [bold]Unannotated / annotated risk-density ratio: "
                  f"{rm:.2f}x[/bold]  95% CrI [{rlo:.2f}, {rhi:.2f}]")
    console.print(f"  P(unannotated carries more latent crash risk) = {p_gt1:.4f}")
    res["ratio"] = {"median": rm, "ci": [rlo, rhi], "p_gt_1": p_gt1}

    (REAL / "risk_density.json").write_text(json.dumps(res, indent=2))
    console.print("[dim]-> evals/runs/real/risk_density.json[/dim]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
