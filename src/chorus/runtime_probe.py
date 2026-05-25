"""L3 helper — recover Spec_runtime by observing the function on representative inputs.

A "probe" is a (label, callable_producing_input, predicate_on_outcome) triple. The
predicate is applied to whichever of (return_value, raised_exception) materialized.

This module deliberately keeps probe specification *manual* — the user defines what
runtime evidence to gather for a target function. For the headline ``groupby`` case
study we ship a curated probe set. Auto-generating probes from constraints would mean
running arbitrary code with arbitrary inputs, which is out of scope for a hackathon.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from .types import ConstraintEvidence


@dataclass
class Probe:
    constraint_id: str
    description: str
    make_input: Callable[[], tuple]                  # returns args to call the function with
    predicate: Callable[[Any, Exception | None], bool]  # supports the constraint?


def probe_function(fn: Callable, probes: list[Probe]) -> list[ConstraintEvidence]:
    """Run each probe and emit a ConstraintEvidence-like record with binary support."""
    out: list[ConstraintEvidence] = []
    for p in probes:
        try:
            args = p.make_input()
        except Exception as exc:
            out.append(ConstraintEvidence(
                constraint_id=p.constraint_id,
                description=p.description,
                voice="runtime",
                n_observable=1.0, n_supporting=0.0, support=0.0,
                ci_low=0.0, ci_high=1.0,
                supporting_sites=[], contradicting_sites=[("<probe-input-failed>", 0)],
            ))
            continue

        result: Any = None
        err: Exception | None = None
        try:
            result = fn(*args)
            # For iterators (e.g. groupby), force evaluation so we observe behavior.
            try:
                _ = list(result) if hasattr(result, "__iter__") and not isinstance(result, (str, bytes, dict)) else result
            except Exception as exc:
                err = exc
        except Exception as exc:
            err = exc

        supports = p.predicate(result, err)
        out.append(ConstraintEvidence(
            constraint_id=p.constraint_id,
            description=p.description,
            voice="runtime",
            n_observable=1.0,
            n_supporting=1.0 if supports else 0.0,
            support=1.0 if supports else 0.0,
            ci_low=1.0 if supports else 0.0,
            ci_high=1.0 if supports else 0.0,
            supporting_sites=[("<runtime-probe>", 0)] if supports else [],
            contradicting_sites=[] if supports else [("<runtime-probe>", 0)],
        ))
    return out
