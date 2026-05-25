"""Tests for L1.5 trust scoring.

The weighting formula is auditable; we test that the qualitative orderings hold:
  - internal callers get higher w_intent than external callers
  - test callers get higher w_intent and lower w_defacto than production callers
  - exception-wrapped callers get lower w_intent
"""
from __future__ import annotations

import textwrap
from pathlib import Path

from chorus.harvester import harvest_corpus
from chorus.trust import score_call_sites


def _write(tmp_path: Path, sub: str, src: str) -> None:
    p = tmp_path / sub
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(textwrap.dedent(src))


def test_test_caller_has_higher_intent_lower_defacto(tmp_path: Path):
    _write(tmp_path, "src/lib.py", """
        from itertools import groupby
        def f(xs):
            return list(groupby(xs))
    """)
    _write(tmp_path, "tests/test_lib.py", """
        from itertools import groupby
        def test_groupby():
            assert list(groupby([1, 1, 2])) is not None
    """)
    sites = harvest_corpus(tmp_path, "groupby")
    scored = score_call_sites(sites, tmp_path, target_package_root=None)
    test_site = next(s for s in scored if "tests/test_lib.py" in s.features.file_path)
    prod_site = next(s for s in scored if "src/lib.py" in s.features.file_path)
    assert test_site.w_intent > prod_site.w_intent, (test_site.w_intent, prod_site.w_intent)
    assert test_site.w_defacto < prod_site.w_defacto, (test_site.w_defacto, prod_site.w_defacto)


def test_typed_caller_has_higher_intent(tmp_path: Path):
    _write(tmp_path, "typed.py", """
        from itertools import groupby
        def f(xs: list) -> list:
            return list(groupby(xs))
    """)
    _write(tmp_path, "untyped.py", """
        from itertools import groupby
        def f(xs):
            return list(groupby(xs))
    """)
    sites = harvest_corpus(tmp_path, "groupby")
    scored = score_call_sites(sites, tmp_path, target_package_root=None)
    typed = next(s for s in scored if "typed.py" in s.features.file_path and "untyped" not in s.features.file_path)
    untyped = next(s for s in scored if "untyped.py" in s.features.file_path)
    assert typed.w_intent > untyped.w_intent


def test_try_wrapped_caller_has_lower_intent(tmp_path: Path):
    _write(tmp_path, "defensive.py", """
        from itertools import groupby
        def f(xs):
            try:
                return list(groupby(xs))
            except TypeError:
                return []
    """)
    _write(tmp_path, "confident.py", """
        from itertools import groupby
        def f(xs):
            return list(groupby(xs))
    """)
    sites = harvest_corpus(tmp_path, "groupby")
    scored = score_call_sites(sites, tmp_path, target_package_root=None)
    defensive = next(s for s in scored if "defensive.py" in s.features.file_path)
    confident = next(s for s in scored if "confident.py" in s.features.file_path)
    assert defensive.w_intent < confident.w_intent


def test_internal_caller_has_higher_intent(tmp_path: Path):
    """When target_package_root is given, callers inside it should score higher intent."""
    pkg_root = tmp_path / "mypkg"
    pkg_root.mkdir()
    _write(tmp_path, "mypkg/internal.py", """
        from itertools import groupby
        def f(xs):
            return list(groupby(xs))
    """)
    _write(tmp_path, "external.py", """
        from itertools import groupby
        def g(xs):
            return list(groupby(xs))
    """)
    sites = harvest_corpus(tmp_path, "groupby")
    scored = score_call_sites(sites, tmp_path, target_package_root=pkg_root)
    internal = next(s for s in scored if "mypkg" in s.features.file_path)
    external = next(s for s in scored if "mypkg" not in s.features.file_path)
    assert internal.w_intent > external.w_intent
    assert internal.w_defacto < external.w_defacto


def test_weights_are_within_bounds(tmp_path: Path):
    """Sanity: all weights stay within the documented [0.1, 3.0] envelope."""
    _write(tmp_path, "a.py", "from itertools import groupby\nlist(groupby([1, 2, 3]))\n")
    sites = harvest_corpus(tmp_path, "groupby")
    scored = score_call_sites(sites, tmp_path, target_package_root=None)
    for s in scored:
        assert 0.1 <= s.w_intent <= 3.0
        assert 0.1 <= s.w_defacto <= 3.0
