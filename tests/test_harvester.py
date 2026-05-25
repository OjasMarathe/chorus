"""Tests for the L1 call-site harvester.

We construct minimal Python source strings exhibiting each feature we extract
(guards, try/except, return usage, mutability) and verify the harvester records
them correctly.
"""
from __future__ import annotations

import textwrap
from pathlib import Path

from chorus.harvester import harvest_file, harvest_corpus


def _write_and_harvest(tmp_path: Path, src: str, target: str = "groupby"):
    p = tmp_path / "caller.py"
    p.write_text(textwrap.dedent(src))
    return harvest_file(p, target)


def test_finds_bare_name_call(tmp_path: Path):
    sites = _write_and_harvest(tmp_path, """
        from itertools import groupby
        def f(xs):
            for k, g in groupby(xs):
                pass
    """)
    assert len(sites) == 1
    assert sites[0].enclosing_function == "f"


def test_finds_attribute_call(tmp_path: Path):
    sites = _write_and_harvest(tmp_path, """
        import itertools
        def f(xs):
            return list(itertools.groupby(xs))
    """)
    assert len(sites) == 1


def test_records_pre_call_guard(tmp_path: Path):
    sites = _write_and_harvest(tmp_path, """
        from itertools import groupby
        def f(xs):
            assert xs is not None
            for k, g in groupby(xs):
                pass
    """)
    assert any("assert" in g for g in sites[0].pre_call_guards), sites[0].pre_call_guards


def test_records_try_except_context(tmp_path: Path):
    sites = _write_and_harvest(tmp_path, """
        from itertools import groupby
        def f(xs):
            try:
                for k, g in groupby(xs):
                    pass
            except TypeError:
                pass
    """)
    assert sites[0].in_try_block
    assert any("TypeError" in c for c in sites[0].caught_exceptions)


def test_records_iterable_return_usage(tmp_path: Path):
    sites = _write_and_harvest(tmp_path, """
        from itertools import groupby
        def f(xs):
            for k, g in groupby(xs):
                pass
    """)
    assert sites[0].return_used_as_iterable


def test_records_subscript_return_usage(tmp_path: Path):
    sites = _write_and_harvest(tmp_path, """
        def f(xs):
            return groupby(xs)[0]
    """, target="groupby")
    assert sites[0].return_subscripted


def test_records_coerce_to_list(tmp_path: Path):
    sites = _write_and_harvest(tmp_path, """
        from itertools import groupby
        def f(xs):
            return list(groupby(xs))
    """)
    assert sites[0].return_used_as_iterable
    assert "list" in sites[0].return_coerced_to


def test_records_arg_count_and_literal(tmp_path: Path):
    sites = _write_and_harvest(tmp_path, """
        from itertools import groupby
        def f():
            return list(groupby([1, 2, 2, 3]))
    """)
    assert sites[0].arg_count == 1
    assert sites[0].arg_is_literal == [False]   # a List literal is NOT a "Constant" literal


def test_finds_calls_inside_lambdas_and_comprehensions(tmp_path: Path):
    sites = _write_and_harvest(tmp_path, """
        from itertools import groupby
        def f(xs):
            return [list(g) for k, g in groupby(xs)]
    """)
    # The call should be discovered; the listcomp's parent makes it iterable.
    assert len(sites) >= 1


def test_no_calls_when_target_absent(tmp_path: Path):
    sites = _write_and_harvest(tmp_path, """
        def f(xs):
            return sorted(xs)
    """, target="groupby")
    assert sites == []


def test_corpus_walk(tmp_path: Path):
    (tmp_path / "a.py").write_text("from itertools import groupby\ngroupby([1])\n")
    (tmp_path / "b.py").write_text("from itertools import groupby\ndef g(): return groupby([2])\n")
    (tmp_path / "c.py").write_text("print('no calls here')\n")
    sites = harvest_corpus(tmp_path, "groupby")
    assert len(sites) == 2
