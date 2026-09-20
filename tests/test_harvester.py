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


# ---- import-aware (module-qualified) matching ----

def test_import_aware_matches_from_import(tmp_path: Path):
    sites = _write_and_harvest(tmp_path, """
        from itertools import groupby
        def f(xs):
            return list(groupby(xs))
    """, target="itertools.groupby")
    assert len(sites) == 1


def test_import_aware_matches_module_alias(tmp_path: Path):
    sites = _write_and_harvest(tmp_path, """
        import itertools as it
        def f(xs):
            return list(it.groupby(xs))
    """, target="itertools.groupby")
    assert len(sites) == 1


def test_import_aware_matches_plain_module_import(tmp_path: Path):
    sites = _write_and_harvest(tmp_path, """
        import itertools
        def f(xs):
            return list(itertools.groupby(xs))
    """, target="itertools.groupby")
    assert len(sites) == 1


def test_import_aware_honors_as_alias_on_name(tmp_path: Path):
    sites = _write_and_harvest(tmp_path, """
        from itertools import groupby as gb
        def f(xs):
            return list(gb(xs))
    """, target="itertools.groupby")
    assert len(sites) == 1


def test_import_aware_rejects_pandas_groupby(tmp_path: Path):
    """The key false-positive fix: pandas df.groupby must NOT match itertools.groupby."""
    sites = _write_and_harvest(tmp_path, """
        import pandas as pd
        def f(df):
            return df.groupby("col").sum()
    """, target="itertools.groupby")
    assert sites == []


def test_import_aware_rejects_bare_call_without_import(tmp_path: Path):
    """A bare groupby() with no itertools import should not match in module-qualified mode."""
    sites = _write_and_harvest(tmp_path, """
        def f(xs):
            return groupby(xs)   # some other local groupby, not itertools
    """, target="itertools.groupby")
    assert sites == []


def test_import_aware_rejects_wrong_module_alias(tmp_path: Path):
    """obj.match must not match re.match when obj isn't the re module."""
    sites = _write_and_harvest(tmp_path, """
        import re
        def f(pattern, s):
            compiled = re.compile(pattern)
            return compiled.match(s)   # Pattern.match, NOT re.match
    """, target="re.match")
    # re.compile is not our target; compiled.match is a method on a Pattern object,
    # and `compiled` is not the `re` module alias, so it must not match.
    assert sites == []


def test_import_aware_matches_re_match(tmp_path: Path):
    sites = _write_and_harvest(tmp_path, """
        import re
        def f(s):
            return re.match(r"\\d+", s).group(0)
    """, target="re.match")
    assert len(sites) == 1
    # Direct-chain .group() on the call result — the None-unsafe usage pattern Chorus
    # detects (a caller assuming re.match never returns None).
    assert ".group" in sites[0].return_attribute_accessed


def test_via_variable_attribute_tracked(tmp_path: Path):
    """Bounded local-variable usage tracking: m = re.match(...); m.group() should now
    register attribute access on the result (a None-unsafe usage)."""
    sites = _write_and_harvest(tmp_path, """
        import re
        def f(s):
            m = re.match(r"\\d+", s)
            return m.group(0)
    """, target="re.match")
    assert len(sites) == 1
    assert ".group" in sites[0].return_attribute_accessed
    assert sites[0].return_compared_to_none is False  # no None check → reckless caller


def test_via_variable_none_check_tracked(tmp_path: Path):
    """m = re.match(...); if m is None: ... should register a None comparison."""
    sites = _write_and_harvest(tmp_path, """
        import re
        def f(s):
            m = re.match(r"\\d+", s)
            if m is None:
                return None
            return m.group(0)
    """, target="re.match")
    assert len(sites) == 1
    assert sites[0].return_compared_to_none is True  # careful caller


def test_via_variable_truthiness_check_tracked(tmp_path: Path):
    """m = re.match(...); if m: ... counts as a None-guard (truthiness check)."""
    sites = _write_and_harvest(tmp_path, """
        import re
        def f(s):
            m = re.match(r"\\d+", s)
            if m:
                return m.group(0)
            return None
    """, target="re.match")
    assert len(sites) == 1
    assert sites[0].return_compared_to_none is True


def test_via_variable_stops_at_rebind(tmp_path: Path):
    """Usage of the name after it is reassigned should NOT be attributed to our call."""
    sites = _write_and_harvest(tmp_path, """
        import re
        def f(s):
            m = re.match(r"\\d+", s)
            m = something_else()
            return m.group(0)
    """, target="re.match")
    assert len(sites) == 1
    # the .group() happens after m was rebound, so it must not be attributed
    assert sites[0].return_attribute_accessed == []


def test_assert_is_recognised_as_a_none_guard(tmp_path: Path):
    """`assert m` guards the dereference just as `if m:` does.

    Regression test for the defect the manual risk triage surfaced: assert-guarded
    sites were counted as unguarded, inflating the reported latent-crash rate.
    """
    sites = _write_and_harvest(tmp_path, """
        import re
        def f(line):
            mo = re.match(r"x(\\d+)", line)
            assert mo, line
            return mo.group(1)
    """, target="re.match")
    assert len(sites) == 1
    assert sites[0].return_compared_to_none is True
    assert sites[0].return_attribute_accessed == [".group"]


def test_assert_with_explicit_none_comparison_still_guards(tmp_path: Path):
    sites = _write_and_harvest(tmp_path, """
        import re
        def f(line):
            mo = re.search(r"x", line)
            assert mo is not None
            return mo.group(0)
    """, target="re.search")
    assert len(sites) == 1
    assert sites[0].return_compared_to_none is True


def test_unguarded_dereference_is_still_reported_as_unguarded(tmp_path: Path):
    """The fix must not make everything look guarded."""
    sites = _write_and_harvest(tmp_path, """
        import re
        def f(line):
            mo = re.match(r"x", line)
            return mo.group(0)
    """, target="re.match")
    assert len(sites) == 1
    assert sites[0].return_compared_to_none is False
    assert sites[0].return_attribute_accessed == [".group"]


def test_bool_short_circuit_is_a_none_guard(tmp_path: Path):
    """`bool(m) and m.group(1)` never dereferences None. Found by manual triage."""
    sites = _write_and_harvest(tmp_path, """
        import re
        def f(s):
            match = re.search(r"x(\\\\d+)", s)
            return bool(match) and int(match.group(1))
    """, target="re.search")
    assert sites[0].return_compared_to_none is True


def test_unittest_assertion_is_a_none_guard(tmp_path: Path):
    """`self.assertIsNotNone(m)` aborts before the dereference. Found by manual triage."""
    sites = _write_and_harvest(tmp_path, """
        import re
        def test_thing(self):
            m = re.search(r"x", "y")
            self.assertIsNotNone(m)
            return m.group(0)
    """, target="re.search")
    assert sites[0].return_compared_to_none is True


def test_unrelated_call_is_not_treated_as_a_guard(tmp_path: Path):
    """Negative control: passing the match to some other function is NOT a guard."""
    sites = _write_and_harvest(tmp_path, """
        import re
        def f(s):
            m = re.search(r"x", s)
            log(m)
            return m.group(0)
    """, target="re.search")
    assert sites[0].return_compared_to_none is False
