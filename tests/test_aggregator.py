"""Tests for the L2 aggregator and constraint library.

We construct small synthetic corpora where the ground-truth spec is obvious by inspection
and verify the aggregator recovers it.
"""
from __future__ import annotations

import textwrap
from pathlib import Path

from chorus.aggregator import aggregate_voice, wilson_ci
from chorus.harvester import harvest_corpus
from chorus.trust import score_call_sites


def _write(tmp_path: Path, sub: str, src: str) -> None:
    p = tmp_path / sub
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(textwrap.dedent(src))


def test_wilson_ci_basics():
    # 8/10 → mid-range support, CI should be wide-ish on small n.
    lo, hi = wilson_ci(0.8, 10)
    assert 0 <= lo < 0.8 < hi <= 1
    # 100/100 → upper bound 1, lower bound well above 0.5
    lo2, hi2 = wilson_ci(1.0, 100)
    assert lo2 > 0.95
    assert hi2 == 1.0


def test_aggregator_accepts_unanimous_return_iterable(tmp_path: Path):
    """If every caller iterates the return, return_iterable should be accepted."""
    for i in range(8):
        _write(tmp_path, f"caller{i}.py", f"""
            from itertools import groupby
            def f{i}(xs):
                for k, g in groupby(xs):
                    pass
        """)
    sites = harvest_corpus(tmp_path, "groupby")
    scored = score_call_sites(sites, tmp_path, target_package_root=None)
    spec = aggregate_voice(scored, voice="defacto", accept_floor=0.6)
    ids = {e.constraint_id for e in spec.accepted}
    assert "return_iterable" in ids, ids


def test_aggregator_rejects_no_evidence(tmp_path: Path):
    """If no caller subscripts the return, return_subscriptable should NOT be accepted."""
    for i in range(8):
        _write(tmp_path, f"caller{i}.py", f"""
            from itertools import groupby
            def f{i}(xs):
                for k, g in groupby(xs):
                    pass
        """)
    sites = harvest_corpus(tmp_path, "groupby")
    scored = score_call_sites(sites, tmp_path, target_package_root=None)
    spec = aggregate_voice(scored, voice="defacto", accept_floor=0.6)
    accepted_ids = {e.constraint_id for e in spec.accepted}
    assert "return_subscriptable" not in accepted_ids


def test_aggregator_surfaces_sorted_arg(tmp_path: Path):
    """If the majority of callers sort the input before calling groupby, that constraint
    should be picked up."""
    # 6 callers sort first, 2 don't.
    for i in range(6):
        _write(tmp_path, f"sorter{i}.py", f"""
            from itertools import groupby
            def f{i}(xs):
                return list(groupby(sorted(xs)))
        """)
    for i in range(2):
        _write(tmp_path, f"naive{i}.py", f"""
            from itertools import groupby
            def f{i}(xs):
                return list(groupby(xs))
        """)
    sites = harvest_corpus(tmp_path, "groupby")
    scored = score_call_sites(sites, tmp_path, target_package_root=None)
    spec = aggregate_voice(scored, voice="defacto", accept_floor=0.6)
    # At 6/8 the CI might not clear 0.6 — but the constraint should at least be ambiguous,
    # not absent from the spec entirely.
    all_ids = {e.constraint_id for e in spec.accepted + spec.ambiguous}
    assert "arg0_sorted_before_call" in all_ids, all_ids


def test_intent_vs_defacto_can_disagree(tmp_path: Path):
    """Tests sort the input (high intent signal); production callers often don't.
    Verify intent voice favors sorted-arg more strongly than defacto."""
    # 4 tests that sort properly
    for i in range(4):
        _write(tmp_path, f"tests/test_{i}.py", f"""
            from itertools import groupby
            def test_groupby_{i}():
                xs = sorted([3, 1, 2, 1, 3])
                assert list(groupby(xs))
        """)
    # 4 production callers that don't sort
    for i in range(4):
        _write(tmp_path, f"naive{i}.py", f"""
            from itertools import groupby
            def f{i}(xs):
                return list(groupby(xs))
        """)
    sites = harvest_corpus(tmp_path, "groupby")
    scored = score_call_sites(sites, tmp_path, target_package_root=None)
    intent_spec = aggregate_voice(scored, voice="intent", accept_floor=0.5)
    defacto_spec = aggregate_voice(scored, voice="defacto", accept_floor=0.5)

    def support_of(spec, cid):
        for e in spec.accepted + spec.ambiguous + spec.rejected:
            if e.constraint_id == cid:
                return e.support
        return 0.0

    s_intent = support_of(intent_spec, "arg0_sorted_before_call")
    s_defacto = support_of(defacto_spec, "arg0_sorted_before_call")
    # Intent voice (which weighs tests + types higher) should see HIGHER support for
    # sorting than defacto (which weighs external/production code higher).
    assert s_intent > s_defacto, (s_intent, s_defacto)
