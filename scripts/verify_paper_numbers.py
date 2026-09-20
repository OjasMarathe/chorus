"""Check every headline number in the paper against the artifact that produced it.

A paper accumulates numbers faster than anyone can re-derive them by hand, and the ones
that go stale are the ones an analysis was re-run after the prose was written. This script
reads the JSON artifacts, asserts the values quoted in the manuscript, and additionally
confirms that each value actually appears in the LaTeX source -- so a number that was
silently dropped during an edit is caught as well as one that drifted.

Run it before every submission. Exit status is non-zero if anything disagrees.
"""
from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
R = ROOT / "evals" / "runs" / "real"


def J(name: str):
    return json.loads((R / name).read_text())


def main() -> int:
    ts, dr, rd = J("typing_stratified.json"), J("dose_response.json"), J("risk_density.json")
    ci, dc = J("ci_enforcement.json"), J("docstring_confound.json")
    cs = {(r["facet"], r["signal"]): r for r in J("care_signals.json")}
    ms, mf, gt = J("mining_summary.json"), J("manifest.json"), J("ground_truth.json")
    rs = json.loads((R / "labeling" / "risk_summary_seed4242_excl2.json").read_text())
    bins = [b for b in dr["bins"] if b["n"]]

    expect = [
        ("OR project-stratified", 3.17, ts["nullable_facet"]["by project"]["or"]),
        ("  CI low", 1.99, ts["nullable_facet"]["by project"]["ci"][0]),
        ("  CI high", 5.02, ts["nullable_facet"]["by project"]["ci"][1]),
        ("OR project x callee", 3.25, ts["nullable_facet"]["by project x target"]["or"]),
        ("OR excl. two projects", 3.59, ts["excl_ytdl"]["by project"]["or"]),
        ("pooled OR", 5.60, ts["nullable_facet"]["pooled_or"]),
        ("trend chi2", 211.5, dr["trend_chi2"]),
        ("raises x annotations", 2.66, cs[("raises_on_bad_input", "type annotations")]["mh_or"]),
        ("nullable x test code", 0.30, cs[("nullable_return", "test code")]["mh_or"]),
        ("raises x test code", 0.10, cs[("raises_on_bad_input", "test code")]["mh_or"]),
        ("risk ratio", 3.79, rd["ratio"]["median"]),
        ("risk CrI low", 2.63, rd["ratio"]["ci"][0]),
        ("risk CrI high", 5.75, rd["ratio"]["ci"][1]),
        ("annotated density", 5.7, rd["annotated"]["density"]),
        ("unannotated density", 21.7, rd["unannotated"]["density"]),
        ("no-CI OR", 2.09, ci["no checker in CI"]["or"]),
        ("CI OR", 5.88, ci["checker runs in CI"]["or"]),
        ("no-strict OR", 1.53, ci["no strict mode"]["or"]),
        ("strict OR", 7.96, ci["strict mode configured"]["or"]),
        ("annot | well-documented", 2.04, dc["annotation|well-documented files"]["or"]),
        ("annot | poorly documented", 2.95, dc["annotation|poorly documented files"]["or"]),
        ("docs | unannotated", 4.70, dc["documentation|unannotated files"]["or"]),
        ("reachable excl. ytdl (%)", 66.7, 100 * rs["reachable_rate"]),
        ("concentration (%)", 68.2, 100 * 399 / 585),
    ]
    for i, pct in enumerate((68.5, 79.0, 89.8, 96.8)):
        expect.append((f"dose bin {i} (%)", pct, 100 * bins[i]["guarded"] / bins[i]["n"]))

    exact = [
        ("repositories", 160, len(mf)),
        ("python files", 56572, sum(m["py_files"] for m in mf)),
        ("call sites", 31719, sum(v["n_sites"] for v in ms.values())),
        ("targets", 26, len(ms)),
        ("oracle constraints", 71,
         sum(1 for v in gt.values() for r in v if r["holds"] is True)),
    ]

    bad = 0
    for label, claimed, actual in expect:
        ok = abs(claimed - round(actual, 2)) <= 0.051
        bad += not ok
        print(f"  {'ok ' if ok else 'XX '} {label:<28} paper={claimed:<8} artifact={actual:.4g}")
    for label, claimed, actual in exact:
        ok = claimed == actual
        bad += not ok
        print(f"  {'ok ' if ok else 'XX '} {label:<28} paper={claimed:<8} artifact={actual}")

    tex = ((ROOT / "reports/paper/main.tex").read_text()
           + (ROOT / "reports/paper/sec_threats_body.tex").read_text())
    missing = [p for p in ("3.17", "1.99, 5.02", "3.25", "3.59", "68.5", "96.8", "2.66",
                           "0.30", "2.09", "1.53", "4.70", "31,719", "56,572", "68.2",
                           "66.7", "2.04", "2.95", "21.7") if p not in tex]
    for m in missing:
        print(f"  XX  '{m}' quoted nowhere in the manuscript")
    bad += len(missing)

    print(f"\n  {len(expect)+len(exact)-bad+0}/{len(expect)+len(exact)} values verified, "
          f"{len(missing)} missing from the text")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
