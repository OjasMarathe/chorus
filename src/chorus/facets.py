"""Single source of truth for what each contract facet observes.

Several analyses in this study ask the same question of the same call sites -- did the
caller discharge the obligation? -- and every one of them needs the same answer. When each
script carried its own copy of the predicate the copies drifted: the nullable-return
population was defined one way in the stratified analysis and another in the per-signal
sweep, which produced two slightly different odds ratios (3.17 and 3.13) for what a reader
would reasonably take to be one quantity.

Defining the predicates once, here, makes that class of discrepancy impossible. Every
analysis script imports from this module; none defines its own.
"""
from __future__ import annotations

from typing import Callable


def nullable_status(s: dict) -> bool | None:
    """Did the caller guard a possibly-None result?

    True   the caller checked it (compared against None, tested for truthiness, asserted,
           or sits inside a try that would catch the resulting AttributeError)
    False  the caller dereferenced it -- attribute access or subscript -- unguarded
    None   the site says nothing either way (the result is passed along or unused), so it
           is excluded from the denominator rather than counted as careless
    """
    careful = s["return_compared_to_none"] or s["in_try_block"]
    dereferenced = bool(s["return_attribute_accessed"]) or s["return_subscripted"]
    if careful:
        return True
    if dereferenced:
        return False
    return None


def raises_status(s: dict) -> bool | None:
    """Did the caller handle the exception the callee can raise?"""
    return bool(s["in_try_block"])


def lifecycle_status(s: dict) -> bool | None:
    """Did the caller scope a resource-returning call with `with`?"""
    if s["return_unused"]:
        return None
    return bool(s["inside_with_block"])


# facet -> predicate returning True (discharged), False (not), or None (not applicable)
STATUS: dict[str, Callable[[dict], bool | None]] = {
    "nullable_return": nullable_status,
    "raises_on_bad_input": raises_status,
    "resource_lifecycle": lifecycle_status,
}
