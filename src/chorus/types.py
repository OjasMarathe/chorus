"""Shared data types across Chorus pipeline layers.

Design principle: every datatype is JSON-serializable so the pipeline emits a paper trail
the reviewer (or downstream tooling) can replay without re-running the analysis.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


# --- L1: per-call-site symbolic features --------------------------------------

@dataclass
class CallSiteFeatures:
    """Deterministic, purely-symbolic features of one call to the target function."""
    # Provenance.
    file_path: str
    line_number: int
    enclosing_function: str | None  # name of the function/method containing the call

    # Pre-call guards present in the enclosing scope, in source order.
    # Each entry is a short human-readable string ("assert x is not None",
    # "isinstance(y, dict)") so the report is auditable.
    pre_call_guards: list[str] = field(default_factory=list)

    # Exception handling context.
    in_try_block: bool = False
    caught_exceptions: list[str] = field(default_factory=list)  # exception types caught
    raises_in_except: bool = False  # `raise` inside the except — defensive caller

    # Return-value usage (how the immediate result is consumed).
    return_used_as_iterable: bool = False
    return_subscripted: bool = False
    return_attribute_accessed: list[str] = field(default_factory=list)  # ['.lower', '.upper']
    return_coerced_to: list[str] = field(default_factory=list)  # ['str', 'int', 'bool']
    return_compared_to_none: bool = False
    return_awaited: bool = False
    return_unused: bool = False

    # Argument properties at this call site (lightweight; not full type inference).
    arg_count: int = 0
    arg_types_inferred: list[str | None] = field(default_factory=list)
    arg_is_literal: list[bool] = field(default_factory=list)

    # Mutability cues.
    inside_with_block: bool = False  # call appears inside a context manager
    caller_mutates_return: bool = False  # caller calls a mutating method on the return


# --- L1.5: trust weights ------------------------------------------------------

@dataclass
class CallSiteWithTrust:
    """A CallSiteFeatures augmented with the two trust weights and the inputs that
    produced them. The inputs are kept so the weighting is auditable in the report."""
    features: CallSiteFeatures
    is_test_code: bool
    is_internal_caller: bool
    module_inbound_degree: int
    has_type_annotations: bool
    exception_handler_depth: int
    caller_mtime: float | None  # unix timestamp, None if not under git
    w_intent: float
    w_defacto: float


# --- L2: probabilistic aggregator outputs ------------------------------------

@dataclass
class ConstraintEvidence:
    """A single candidate constraint with weighted-support statistics per voice."""
    constraint_id: str         # e.g. "arg0_non_none", "return_iterable"
    description: str           # human-readable, used in reports
    voice: str                 # "intent" | "defacto"
    n_observable: float        # weighted count of sites where this constraint is observable
    n_supporting: float        # weighted count of sites whose features support it
    support: float             # n_supporting / n_observable, in [0, 1]
    ci_low: float              # Wilson 95% lower bound
    ci_high: float             # Wilson 95% upper bound
    supporting_sites: list[tuple[str, int]] = field(default_factory=list)  # (file, line) examples
    contradicting_sites: list[tuple[str, int]] = field(default_factory=list)


@dataclass
class VoiceSpec:
    """The aggregated spec inferred from one voice (intent or defacto)."""
    voice: str  # "intent" | "defacto"
    accepted: list[ConstraintEvidence] = field(default_factory=list)
    ambiguous: list[ConstraintEvidence] = field(default_factory=list)
    rejected: list[ConstraintEvidence] = field(default_factory=list)


# --- L3: drift findings -------------------------------------------------------

@dataclass
class DriftFinding:
    """A classified disagreement across the four voices."""
    kind: str        # "consensus_zone" | "stale_docs" | "caller_misuse"
                     # | "behavior_bug" | "latent_bug"
    constraint_id: str
    description: str
    voices_that_agree: list[str]
    voices_that_disagree: list[str]
    evidence_snippets: list[str] = field(default_factory=list)
    severity: str = "info"  # "info" | "warning" | "error"


@dataclass
class ChorusReport:
    """End-to-end Chorus output for one target function."""
    target_name: str
    target_module: str
    target_signature: str
    n_call_sites: int

    # Layer outputs (every layer's intermediate state is preserved).
    call_sites: list[CallSiteWithTrust] = field(default_factory=list)
    spec_intent: VoiceSpec | None = None
    spec_defacto: VoiceSpec | None = None
    spec_docs: list[ConstraintEvidence] = field(default_factory=list)
    spec_runtime: list[ConstraintEvidence] = field(default_factory=list)
    drift_findings: list[DriftFinding] = field(default_factory=list)

    # Layer 4 outputs.
    nl_summary: str = ""
    drafted_lean_spec: str = ""
    drift_narrations: dict[str, str] = field(default_factory=dict)  # finding_id -> NL

    # Provenance.
    corpus_root: str = ""
    elapsed_s: float = 0.0
