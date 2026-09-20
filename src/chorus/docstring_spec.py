"""Parse a function's docstring into a set of constraint-shaped claims.

This is the C-source in the (A=intent, B=defacto, C=docs, D=runtime) tetrad. Docstring
parsing is intentionally cheap — pattern matching for common phrasings. It misses nuance,
which is fine: when the docs are precise we'll match them; when they're vague we'll
under-detect, which surfaces as 'docs missing constraint X' rather than 'docs claim X'.
"""
from __future__ import annotations

import re

from .types import ConstraintEvidence


# Patterns that indicate the docstring asserts a constraint. Each pattern maps to the
# constraint_id used by the L2 aggregator so cross-source comparison is trivial.
_DOC_PATTERNS: list[tuple[str, str, str]] = [
    # (constraint_id, regex, description)
    ("arg0_sorted_before_call", r"\b(?:must|should|needs?\s+to|has\s+to|expected\s+to|requires?\s+to)\s+(?:be\s+|already\s+)?(?:pre[-\s]?|be\s+)?sort", "docstring asserts input must be sorted"),
    ("arg0_sorted_before_call", r"\bsorted\s+(?:input|iterable|sequence|on|by)\b", "docstring mentions sorted input"),
    ("arg0_sorted_before_call", r"\b(?:already\s+sorted|previously\s+sorted|pre[-\s]?sorted)\b", "docstring mentions pre-sorted input"),
    ("arg0_iterable", r"\b(?:iterable|iterator|sequence|list|tuple)\b", "docstring describes input as iterable"),
    ("return_iterable", r"\breturns?\s+(?:an?\s+)?(?:iterator|iterable|generator|sequence|list)\b", "docstring says return is iterable"),
    ("return_iterable", r"\byields?\b", "docstring uses 'yields'"),
    ("return_subscriptable", r"\breturns?\s+(?:a\s+)?(?:list|tuple|sequence|array)\b", "docstring says return is sequence-like"),
    ("may_raise_TypeError", r"raises?\s+TypeError|\bTypeError\b", "docstring lists TypeError"),
    ("may_raise_ValueError", r"raises?\s+ValueError|\bValueError\b", "docstring lists ValueError"),
    ("may_raise_KeyError", r"raises?\s+KeyError|\bKeyError\b", "docstring lists KeyError"),
    ("may_raise_StopIteration", r"raises?\s+StopIteration|\bStopIteration\b", "docstring lists StopIteration"),
    ("arg1_callable", r"\bkey\s*(?:function|callable|arg(?:ument)?)\b", "docstring mentions key callable"),
    ("return_may_be_none", r"\breturns?\s+None\b|\b(?:may|can)\s+return\s+None\b|\bor\s+None\b|\bNone\s+if\b", "docstring says return may be None"),
    ("may_raise_OSError", r"raises?\s+(?:an?\s+)?OSError|\bOSError\b|\bFileExistsError\b", "docstring lists OSError/FileExistsError"),
    ("arg0_non_none", r"\b(?:must (?:not )?be|cannot be|may not be|non[\- ]?None)\b", "docstring asserts non-None"),
]


def parse_docstring(docstring: str | None) -> list[ConstraintEvidence]:
    """Return a list of constraint evidence records derived from the docstring."""
    if not docstring:
        return []
    text = docstring.strip()
    hits: dict[str, list[str]] = {}
    for cid, pattern, desc in _DOC_PATTERNS:
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            hits.setdefault(cid, []).append(desc)
    out: list[ConstraintEvidence] = []
    for cid, descs in hits.items():
        out.append(ConstraintEvidence(
            constraint_id=cid,
            description=" / ".join(descs),
            voice="docs",
            n_observable=1.0, n_supporting=1.0, support=1.0,
            ci_low=1.0, ci_high=1.0,
            supporting_sites=[("<docstring>", 0)],
        ))
    return out
