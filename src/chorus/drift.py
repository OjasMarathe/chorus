"""L3 — Drift detector across the four voices.

Given the per-voice spec sets:

    A = Spec_intent    (from L2 aggregator, intent-weighted)
    B = Spec_defacto   (from L2 aggregator, defacto-weighted)
    C = Spec_docs      (from docstring parsing)
    D = Spec_runtime   (from runtime probing of the actual function)

we classify each constraint into one of five categories:

    consensus_zone   all four sources agree              → adopt verbatim
    stale_docs       A ∧ B ∧ D, ¬C                      → docs need updating
    caller_misuse    C ∧ D, ¬B                           → callers in wild are wrong
    behavior_bug     A ∧ B ∧ C, ¬D                       → function is broken
    latent_bug       intent-support significantly > defacto-support
                                                          → ecosystem relies on
                                                            undesigned behavior

For latent_bug, the test is *not* binary set membership — that throws away statistical
signal. Instead we look at the full ConstraintEvidence from both voices and emit a
finding when:

  (a) the support gap (intent_support − defacto_support) ≥ ``LATENT_BUG_EFFECT_FLOOR``
      (a moderate effect size signal), OR
  (b) the 95 % CIs don't overlap and intent_ci_low > defacto_ci_high
      (a statistically separated signal — stronger).

This catches the case where a constraint is "kind of supported" by both voices but
*differentially* supported — exactly the situation that surfaces hidden ecosystem
assumptions.
"""
from __future__ import annotations

from .types import ConstraintEvidence, DriftFinding, VoiceSpec


# Effect-size threshold for the moderate-signal latent_bug test.
LATENT_BUG_EFFECT_FLOOR = 0.15


def _ids(voice: VoiceSpec | list[ConstraintEvidence]) -> set[str]:
    if isinstance(voice, VoiceSpec):
        return {e.constraint_id for e in voice.accepted}
    return {e.constraint_id for e in voice}


def _all_evidence(voice: VoiceSpec) -> dict[str, ConstraintEvidence]:
    """Index every (accepted, ambiguous, rejected) constraint by id."""
    out: dict[str, ConstraintEvidence] = {}
    for e in voice.accepted + voice.ambiguous + voice.rejected:
        out[e.constraint_id] = e
    return out


def _evidence_lookup(
    *sources: VoiceSpec | list[ConstraintEvidence],
) -> dict[str, list[ConstraintEvidence]]:
    """Build a map constraint_id -> [evidence from each source that supports it]."""
    out: dict[str, list[ConstraintEvidence]] = {}
    for src in sources:
        items = src.accepted if isinstance(src, VoiceSpec) else src
        for e in items:
            out.setdefault(e.constraint_id, []).append(e)
    return out


def detect_drift(
    spec_intent: VoiceSpec,
    spec_defacto: VoiceSpec,
    spec_docs: list[ConstraintEvidence],
    spec_runtime: list[ConstraintEvidence],
) -> list[DriftFinding]:
    A = _ids(spec_intent)
    B = _ids(spec_defacto)
    C = _ids(spec_docs)
    D = _ids(spec_runtime)

    # Full evidence indexes so we can compare per-voice support, not just set membership.
    intent_ev = _all_evidence(spec_intent)
    defacto_ev = _all_evidence(spec_defacto)

    all_ids = A | B | C | D | set(intent_ev) | set(defacto_ev)
    evidence = _evidence_lookup(spec_intent, spec_defacto, spec_docs, spec_runtime)

    findings: list[DriftFinding] = []

    for cid in sorted(all_ids):
        in_A = cid in A
        in_B = cid in B
        in_C = cid in C
        in_D = cid in D
        voices_yes = [n for n, v in (("intent", in_A), ("defacto", in_B), ("docs", in_C), ("runtime", in_D)) if v]
        voices_no = [n for n, v in (("intent", in_A), ("defacto", in_B), ("docs", in_C), ("runtime", in_D)) if not v]
        description = evidence[cid][0].description if cid in evidence else cid

        # --- latent_bug: per-voice support differential -------------------------
        # We compare full evidence for the constraint across both voices and flag a
        # latent_bug when the support gap is at least LATENT_BUG_EFFECT_FLOOR OR the
        # 95 % CIs are statistically separated (stronger signal).
        ev_intent = intent_ev.get(cid)
        ev_defacto = defacto_ev.get(cid)
        if ev_intent is not None and ev_defacto is not None:
            gap = ev_intent.support - ev_defacto.support
            ci_separated = ev_intent.ci_low > ev_defacto.ci_high
            if gap >= LATENT_BUG_EFFECT_FLOOR or ci_separated:
                strength = "statistically separated CIs" if ci_separated else f"support gap {gap:+.0%}"
                findings.append(DriftFinding(
                    kind="latent_bug",
                    constraint_id=cid,
                    description=description,
                    voices_that_agree=["intent"],
                    voices_that_disagree=["defacto"],
                    severity="warning",
                    evidence_snippets=[
                        f"intent voice support: {ev_intent.support:.0%} "
                        f"(95% CI [{ev_intent.ci_low:.2f}, {ev_intent.ci_high:.2f}], n={ev_intent.n_observable:.1f})",
                        f"defacto voice support: {ev_defacto.support:.0%} "
                        f"(95% CI [{ev_defacto.ci_low:.2f}, {ev_defacto.ci_high:.2f}], n={ev_defacto.n_observable:.1f})",
                        f"signal: {strength}",
                    ],
                ))
                continue
            # Also catch the reverse — defacto significantly stronger than intent. That's
            # rare but signals "ecosystem relies on a property the design didn't enforce."
            if -gap >= LATENT_BUG_EFFECT_FLOOR or ev_defacto.ci_low > ev_intent.ci_high:
                findings.append(DriftFinding(
                    kind="latent_bug",
                    constraint_id=cid,
                    description=description,
                    voices_that_agree=["defacto"],
                    voices_that_disagree=["intent"],
                    severity="warning",
                    evidence_snippets=[
                        f"defacto support: {ev_defacto.support:.0%} "
                        f"vs intent support: {ev_intent.support:.0%}",
                    ],
                ))
                continue

        # Fallback set-membership latent_bug (one voice has the constraint accepted, the
        # other does not have it at all). Triggers when a constraint was rejected outright
        # in the other voice rather than just under-supported.
        if in_A != in_B:
            findings.append(DriftFinding(
                kind="latent_bug",
                constraint_id=cid,
                description=description,
                voices_that_agree=voices_yes,
                voices_that_disagree=voices_no,
                severity="warning",
                evidence_snippets=[
                    f"{cid}: present in [{', '.join(voices_yes)}], absent in [{', '.join(voices_no)}]"
                ],
            ))
            continue

        # consensus_zone: all four agree (all in or all out — but "all out" isn't
        # interesting, so we only emit when all four are in)
        if in_A and in_B and in_C and in_D:
            findings.append(DriftFinding(
                kind="consensus_zone",
                constraint_id=cid, description=description,
                voices_that_agree=voices_yes, voices_that_disagree=[],
                severity="info",
            ))
            continue

        # stale_docs: A ∧ B ∧ D ∧ ¬C
        if in_A and in_B and in_D and not in_C:
            findings.append(DriftFinding(
                kind="stale_docs",
                constraint_id=cid, description=description,
                voices_that_agree=voices_yes, voices_that_disagree=["docs"],
                severity="info",
                evidence_snippets=["consensus among intent/defacto/runtime; docstring silent"],
            ))
            continue

        # caller_misuse: C ∧ D ∧ ¬B (docs and runtime agree, defacto disagrees)
        if in_C and in_D and not in_B:
            findings.append(DriftFinding(
                kind="caller_misuse",
                constraint_id=cid, description=description,
                voices_that_agree=["docs", "runtime"], voices_that_disagree=["defacto"],
                severity="warning",
                evidence_snippets=["docs+runtime assert this constraint but production callers do not respect it"],
            ))
            continue

        # behavior_bug: A ∧ B ∧ C ∧ ¬D
        if in_A and in_B and in_C and not in_D:
            findings.append(DriftFinding(
                kind="behavior_bug",
                constraint_id=cid, description=description,
                voices_that_agree=["intent", "defacto", "docs"], voices_that_disagree=["runtime"],
                severity="error",
                evidence_snippets=["intent/defacto/docs assert this; runtime probing fails to confirm"],
            ))
            continue

        # Otherwise: low-coverage signal, skip (no human-actionable finding).

    return findings
