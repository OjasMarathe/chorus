"""L2 — Probabilistic aggregator with weighted Wilson confidence intervals.

Given a list of CallSiteWithTrust records and a library of ConstraintTemplate hypotheses,
this module computes, *per voice* (intent / defacto), a weighted support estimate for each
constraint along with a 95% Wilson CI. Constraints with high lower-CI bounds enter the
voice's accepted spec; those whose CI straddles 0.5 are flagged as ambiguous.

The weighted Wilson CI uses the *effective sample size* n_eff = (Σw)² / Σ(w²) to be honest
about how concentrated the weights are. (If one caller dominates with a huge weight, the CI
should be wider than a naïve count would suggest.)
"""
from __future__ import annotations

import math
from typing import Callable

from .constraints import ConstraintTemplate, default_constraint_library
from .types import CallSiteWithTrust, ConstraintEvidence, VoiceSpec


# Wilson z for 95% two-sided CI.
_WILSON_Z = 1.959963984540054


def wilson_ci(p_hat: float, n_eff: float, z: float = _WILSON_Z) -> tuple[float, float]:
    """Standard Wilson score interval, adapted to weighted (effective) sample size."""
    if n_eff <= 0:
        return (0.0, 1.0)
    denom = 1.0 + z * z / n_eff
    centre = (p_hat + z * z / (2 * n_eff)) / denom
    half = (z / denom) * math.sqrt(p_hat * (1 - p_hat) / n_eff + z * z / (4 * n_eff * n_eff))
    return (max(0.0, centre - half), min(1.0, centre + half))


def _voice_weight(site: CallSiteWithTrust, voice: str) -> float:
    return site.w_intent if voice == "intent" else site.w_defacto


def aggregate_voice(
    sites: list[CallSiteWithTrust],
    voice: str,
    constraints: list[ConstraintTemplate] | None = None,
    accept_floor: float = 0.6,
    ambiguous_band: tuple[float, float] = (0.35, 0.65),
    max_supporting_examples: int = 3,
    existential_floor: float = 0.05,
) -> VoiceSpec:
    """Aggregate one voice's spec from the weighted call sites.

    A constraint is:
      - ACCEPTED into the voice iff ci_low >= accept_floor
      - AMBIGUOUS iff ci_low <= ambiguous_band[1] and ci_high >= ambiguous_band[0]
      - REJECTED otherwise (with low support)
    """
    constraints = constraints or default_constraint_library()
    accepted: list[ConstraintEvidence] = []
    ambiguous: list[ConstraintEvidence] = []
    rejected: list[ConstraintEvidence] = []

    for c in constraints:
        w_observable = 0.0
        w_supporting = 0.0
        w_sq = 0.0
        supporting_examples: list[tuple[str, int]] = []
        contradicting_examples: list[tuple[str, int]] = []

        for s in sites:
            if not c.observable(s.features):
                continue
            w = _voice_weight(s, voice)
            w_observable += w
            w_sq += w * w
            if c.supports(s.features):
                w_supporting += w
                if len(supporting_examples) < max_supporting_examples:
                    supporting_examples.append((s.features.file_path, s.features.line_number))
            else:
                if len(contradicting_examples) < max_supporting_examples:
                    contradicting_examples.append((s.features.file_path, s.features.line_number))

        if w_observable == 0:
            # Constraint not observable in this corpus — skip.
            continue
        p_hat = w_supporting / w_observable
        n_eff = (w_observable * w_observable) / w_sq if w_sq > 0 else 0.0
        ci_low, ci_high = wilson_ci(p_hat, n_eff)

        ev = ConstraintEvidence(
            constraint_id=c.id,
            description=c.description,
            voice=voice,
            n_observable=w_observable,
            n_supporting=w_supporting,
            support=p_hat,
            ci_low=ci_low,
            ci_high=ci_high,
            supporting_sites=supporting_examples,
            contradicting_sites=contradicting_examples,
        )

        # Universal obligations need majority support; existential possibilities need
        # only evidence significantly above zero (see ConstraintTemplate.mode).
        floor = existential_floor if getattr(c, "mode", "universal") == "existential" \
            else accept_floor
        if ci_low >= floor:
            accepted.append(ev)
        elif ci_low <= ambiguous_band[1] and ci_high >= ambiguous_band[0] and ci_high < accept_floor:
            ambiguous.append(ev)
        elif ci_high < ambiguous_band[0]:
            rejected.append(ev)
        else:
            # Spans across the ambiguity band but the lower bound is still below floor;
            # treat as ambiguous so it's surfaced for human review.
            ambiguous.append(ev)

    # Sort each bucket by support descending for readability.
    accepted.sort(key=lambda e: e.support, reverse=True)
    ambiguous.sort(key=lambda e: e.support, reverse=True)
    rejected.sort(key=lambda e: e.support, reverse=True)
    return VoiceSpec(voice=voice, accepted=accepted, ambiguous=ambiguous, rejected=rejected)


def aggregate_both_voices(
    sites: list[CallSiteWithTrust],
    constraints: list[ConstraintTemplate] | None = None,
    accept_floor: float = 0.6,
) -> tuple[VoiceSpec, VoiceSpec]:
    """Convenience wrapper: returns (Spec_intent, Spec_defacto)."""
    return (
        aggregate_voice(sites, "intent", constraints, accept_floor=accept_floor),
        aggregate_voice(sites, "defacto", constraints, accept_floor=accept_floor),
    )
