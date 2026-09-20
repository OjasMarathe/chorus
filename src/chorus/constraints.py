"""Candidate constraint templates.

Each constraint is a hypothesis the aggregator tests against the call-site evidence.
A constraint has two predicates:

  ``observable(site)`` — whether this constraint is relevant for this call site at all
                         (e.g. an "arg0 is non-None" constraint is observable only if
                         the call has an arg0).
  ``supports(site)``    — whether the site's evidence supports the constraint.

Both predicates are pure functions of the symbolic CallSiteFeatures. No LLM. No runtime.

The constraint set is deliberately small (per design discipline rule #3). We focus on
patterns that recur across many functions and that produce believable specs:

  * Argument presence / count
  * Argument is non-None (via preceding guards or non-None literals)
  * Argument is sorted (via prior sort() / sorted() call) — function-specific
  * Argument is a callable (for key= style params)
  * Return is consumed as iterable
  * Return is subscriptable
  * Return may be None (caller checks for None)
  * Function may raise X (caller wraps in try/except)
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

from .types import CallSiteFeatures


@dataclass
class ConstraintTemplate:
    """A candidate spec constraint.

    `mode` says how caller evidence bears on the constraint, and it is not a tuning
    knob -- it follows from what the constraint asserts:

      "universal"    an obligation every caller must discharge, e.g. "the input must be
                     sorted" or "the result must be scoped by `with`". A caller that
                     does not do it is evidence AGAINST the constraint, so the right
                     test is majority support.

      "existential"  a possibility the function exhibits, e.g. "may return None" or
                     "may raise ValueError". Nobody writes a None-check against a value
                     that cannot be None, so a guard is strong positive evidence, while
                     the ABSENCE of a guard is weak evidence -- that caller may simply
                     be wrong, which is precisely the defect class this work reports.
                     Requiring majority support here would make the tool conclude that
                     `re.match` never returns None because most callers fail to check,
                     inferring the contract from the bug. The right test is therefore
                     whether support is significantly above zero.
    """
    id: str
    description: str
    observable: Callable[[CallSiteFeatures], bool]
    supports: Callable[[CallSiteFeatures], bool]
    mode: str = "universal"


# ---------- predicate helpers --------------------------------------------------

def _has_guard_matching(site: CallSiteFeatures, pattern: str) -> bool:
    rx = re.compile(pattern, re.IGNORECASE)
    return any(rx.search(g) for g in site.pre_call_guards)


def _arg_is_literal_non_none(site: CallSiteFeatures, idx: int) -> bool:
    if idx >= len(site.arg_is_literal):
        return False
    if not site.arg_is_literal[idx]:
        return False
    t = site.arg_types_inferred[idx] if idx < len(site.arg_types_inferred) else None
    return t is not None and t != "NoneType"


def _arg_is_container(site: CallSiteFeatures, idx: int) -> bool:
    if idx >= len(site.arg_types_inferred):
        return False
    t = site.arg_types_inferred[idx]
    return t in {"list", "tuple", "set", "dict"}


def _arg_is_callable_expr(site: CallSiteFeatures, idx: int) -> bool:
    """The arg at idx looks like a callable: a lambda, an attribute (.method),
    or a known-callable name (operator.X, methodcaller, itemgetter, etc.)."""
    if idx >= len(site.arg_types_inferred):
        return False
    t = site.arg_types_inferred[idx]
    if t is None:
        return False
    return t in {"lambda", "itemgetter", "attrgetter", "methodcaller"} or t.startswith("get_")


# ---------- the constraint library --------------------------------------------

def _make_arg_present(idx: int) -> ConstraintTemplate:
    return ConstraintTemplate(
        id=f"arg{idx}_present",
        description=f"the call passes at least {idx + 1} positional argument(s)",
        observable=lambda s: True,
        supports=lambda s: s.arg_count >= idx + 1,
    )


def _make_arg_non_none(idx: int) -> ConstraintTemplate:
    return ConstraintTemplate(
        id=f"arg{idx}_non_none",
        description=f"argument {idx} is non-None at the call site",
        observable=lambda s: s.arg_count > idx,
        supports=lambda s: (
            _arg_is_literal_non_none(s, idx)
            or _arg_is_container(s, idx)
            or _has_guard_matching(s, rf"\b(is not None|!=\s*None)\b")
            or _has_guard_matching(s, rf"^if\s+\w+\s*$")  # bare truthiness check
        ),
    )


def _make_arg_iterable(idx: int) -> ConstraintTemplate:
    return ConstraintTemplate(
        id=f"arg{idx}_iterable",
        description=f"argument {idx} is iterable",
        observable=lambda s: s.arg_count > idx,
        supports=lambda s: _arg_is_container(s, idx) or (
            idx < len(s.arg_types_inferred)
            and s.arg_types_inferred[idx] in {"iter", "range", "map", "filter", "enumerate", "zip", "sorted", "reversed"}
        ),
    )


def _make_arg_sorted(idx: int) -> ConstraintTemplate:
    """The caller appears to have sorted argument ``idx`` before the call.

    Detection signals: the inferred arg type is "sorted" (a sorted() expression), OR a
    preceding guard mentions sort/sorted on the argument identifier.
    """
    return ConstraintTemplate(
        id=f"arg{idx}_sorted_before_call",
        description=f"argument {idx} appears to be sorted before the call",
        observable=lambda s: s.arg_count > idx,
        supports=lambda s: (
            (idx < len(s.arg_types_inferred) and s.arg_types_inferred[idx] == "sorted")
            or _has_guard_matching(s, r"\bsort\b|\bsorted\b")
        ),
    )


def _make_arg_callable(idx: int) -> ConstraintTemplate:
    return ConstraintTemplate(
        id=f"arg{idx}_callable",
        description=f"argument {idx} is a callable (e.g. a key function)",
        observable=lambda s: s.arg_count > idx,
        supports=lambda s: _arg_is_callable_expr(s, idx),
    )


def _make_return_iterable() -> ConstraintTemplate:
    return ConstraintTemplate(
        id="return_iterable",
        description="the return value is consumed as an iterable",
        observable=lambda s: not s.return_unused,
        supports=lambda s: s.return_used_as_iterable,
    )


def _make_return_subscriptable() -> ConstraintTemplate:
    return ConstraintTemplate(
        id="return_subscriptable",
        description="the return value is subscripted (e.g. result[0])",
        observable=lambda s: not s.return_unused,
        supports=lambda s: s.return_subscripted,
    )


def _make_return_may_be_none() -> ConstraintTemplate:
    return ConstraintTemplate(
        id="return_may_be_none",
        description="callers check the return value for None",
        observable=lambda s: not s.return_unused,
        supports=lambda s: s.return_compared_to_none,
        mode="existential",
    )


def _make_may_raise(exc_name: str) -> ConstraintTemplate:
    return ConstraintTemplate(
        id=f"may_raise_{exc_name}",
        description=f"the function may raise {exc_name} (callers catch it)",
        observable=lambda s: s.in_try_block,
        supports=lambda s: any(exc_name in c for c in s.caught_exceptions),
        mode="existential",
    )


def _make_used_in_with_block() -> ConstraintTemplate:
    return ConstraintTemplate(
        id="used_in_with_block",
        description="the call is inside a context manager (resource scope)",
        observable=lambda s: True,
        supports=lambda s: s.inside_with_block,
    )


def default_constraint_library(max_args: int = 4) -> list[ConstraintTemplate]:
    """Return the default set of candidate constraints to evaluate.

    ``max_args`` controls how many positional-argument-indexed constraints to emit.
    """
    lib: list[ConstraintTemplate] = []
    for i in range(max_args):
        lib.extend([
            _make_arg_present(i),
            _make_arg_non_none(i),
            _make_arg_iterable(i),
            _make_arg_sorted(i),
            _make_arg_callable(i),
        ])
    lib.extend([
        _make_return_iterable(),
        _make_return_subscriptable(),
        _make_return_may_be_none(),
        _make_used_in_with_block(),
    ])
    for exc in ("TypeError", "ValueError", "KeyError", "AttributeError", "StopIteration", "Exception"):
        lib.append(_make_may_raise(exc))
    return lib
