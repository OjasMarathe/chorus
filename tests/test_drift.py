"""Tests for L3 drift detection.

We construct hand-built VoiceSpec / docs / runtime sets that pin each of the five
finding categories and verify the detector classifies them correctly.
"""
from __future__ import annotations

from chorus.drift import detect_drift
from chorus.types import ConstraintEvidence, VoiceSpec


def _ev(cid: str, voice: str, desc: str = "") -> ConstraintEvidence:
    return ConstraintEvidence(
        constraint_id=cid, description=desc or cid, voice=voice,
        n_observable=1.0, n_supporting=1.0, support=1.0, ci_low=1.0, ci_high=1.0,
    )


def _voice(name: str, ids: list[str]) -> VoiceSpec:
    return VoiceSpec(voice=name, accepted=[_ev(i, name) for i in ids])


def test_consensus_zone_all_four_agree():
    intent = _voice("intent", ["return_iterable"])
    defacto = _voice("defacto", ["return_iterable"])
    docs = [_ev("return_iterable", "docs")]
    runtime = [_ev("return_iterable", "runtime")]
    findings = detect_drift(intent, defacto, docs, runtime)
    consensus = [f for f in findings if f.kind == "consensus_zone"]
    assert len(consensus) == 1 and consensus[0].constraint_id == "return_iterable"


def test_latent_bug_intent_vs_defacto():
    intent = _voice("intent", ["arg0_sorted_before_call"])
    defacto = _voice("defacto", [])  # defacto callers don't sort
    docs: list[ConstraintEvidence] = []
    runtime: list[ConstraintEvidence] = []
    findings = detect_drift(intent, defacto, docs, runtime)
    latent = [f for f in findings if f.kind == "latent_bug"]
    assert len(latent) == 1 and latent[0].constraint_id == "arg0_sorted_before_call"
    assert "intent" in latent[0].voices_that_agree
    assert "defacto" in latent[0].voices_that_disagree


def test_stale_docs_finding():
    intent = _voice("intent", ["return_iterable"])
    defacto = _voice("defacto", ["return_iterable"])
    docs: list[ConstraintEvidence] = []  # docs silent
    runtime = [_ev("return_iterable", "runtime")]
    findings = detect_drift(intent, defacto, docs, runtime)
    stale = [f for f in findings if f.kind == "stale_docs"]
    assert len(stale) == 1


def test_caller_misuse_finding():
    intent = _voice("intent", [])
    defacto = _voice("defacto", [])  # callers don't respect the constraint
    docs = [_ev("arg0_non_none", "docs")]
    runtime = [_ev("arg0_non_none", "runtime")]
    findings = detect_drift(intent, defacto, docs, runtime)
    misuse = [f for f in findings if f.kind == "caller_misuse"]
    assert len(misuse) == 1


def test_behavior_bug_finding():
    intent = _voice("intent", ["return_iterable"])
    defacto = _voice("defacto", ["return_iterable"])
    docs = [_ev("return_iterable", "docs")]
    runtime: list[ConstraintEvidence] = []  # runtime doesn't confirm
    findings = detect_drift(intent, defacto, docs, runtime)
    bug = [f for f in findings if f.kind == "behavior_bug"]
    assert len(bug) == 1
    assert bug[0].severity == "error"


def test_no_finding_when_only_runtime():
    """A constraint that only Spec_runtime reports — no actionable finding."""
    intent = _voice("intent", [])
    defacto = _voice("defacto", [])
    docs: list[ConstraintEvidence] = []
    runtime = [_ev("return_iterable", "runtime")]
    findings = detect_drift(intent, defacto, docs, runtime)
    # No category fits this pattern, so no finding emitted.
    assert findings == []
