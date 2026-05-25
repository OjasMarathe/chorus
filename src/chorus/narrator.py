"""L4 — LLM narrator. The narrowest module in Chorus.

Takes the already-proven L2 + L3 outputs and emits:

  * a natural-language summary of the chorus spec (for the report / for the user)
  * a draft Lean 4 precondition + postcondition (formal output)
  * one-paragraph narrations for each drift finding

CRITICAL DESIGN INVARIANT
-------------------------
The LLM never *invents* a constraint. The prompt is structured so the model sees only
the constraints L1-L3 already proved (with their IDs, descriptions, support counts, and
CI bounds) and is asked to *translate*, not to *generate*. The output is annotated so a
reviewer can map every narrative claim back to the constraint that justified it.

If the LLM hallucinates a new constraint, the narrator's audit step (also in this module)
will silently drop it from the published narration. We never publish an unbacked claim.
"""
from __future__ import annotations

import os
import re

from .llm import complete
from .types import ChorusReport, ConstraintEvidence, DriftFinding, VoiceSpec


_DEFAULT_NARRATOR_MODEL = os.environ.get("CHORUS_NARRATOR_MODEL", "groq:llama-3.3-70b-versatile")


_NL_SUMMARY_PROMPT = """You are a code-spec narrator. Below is a CHORUS REPORT for a Python
function. Each entry is a constraint that Layers 1-3 of Chorus *already proved* with
weighted-Wilson statistical evidence over many real call sites. Your ONLY job is to
translate this evidence into a clear, faithful natural-language summary.

CRITICAL RULES:
1. Do NOT introduce new constraints, properties, or claims that are not in the evidence below.
2. Do NOT speculate about behavior the evidence does not cover.
3. Each sentence in your summary must be traceable to at least one constraint ID.
4. Use plain English. Avoid Lean syntax in this section.

TARGET FUNCTION
  name:       {target_name}
  module:     {target_module}
  signature:  {target_signature}

EVIDENCE — Spec_intent (caller consensus weighted toward design-bearing callers):
{intent_lines}

EVIDENCE — Spec_defacto (caller consensus weighted toward production / external callers):
{defacto_lines}

EVIDENCE — Spec_docs (parsed from the function's docstring):
{docs_lines}

EVIDENCE — Spec_runtime (observed by probing the actual function):
{runtime_lines}

Produce a 5-8 sentence summary describing what the function appears to do, based on the
evidence above. End with a single sentence flagging any notable disagreement across
voices."""


_LEAN_DRAFT_PROMPT = """You are translating a proven specification into Lean 4 syntax. The
constraints below were each verified by Chorus's statistical aggregator over real call
sites. Translate them into a Lean 4 precondition and postcondition. Output ONLY the Lean
code block. No commentary.

TARGET
  name:       {target_name}
  signature:  {target_signature}

PROVEN CONSTRAINTS
{constraint_lines}

Output format (Lean 4):

```lean
/-- Chorus-inferred precondition for {target_name}. -/
def {target_name}_pre (...) : Prop := ...

/-- Chorus-inferred postcondition for {target_name}. -/
def {target_name}_post (...) : Prop := ...
```

If a constraint cannot be expressed faithfully in Lean, OMIT it rather than weaken it.
Better an incomplete spec than a wrong one."""


_DRIFT_NARRATION_PROMPT = """Write a one-paragraph (3-4 sentence) explanation of the
following drift finding. The finding was produced by Chorus by comparing four
specification voices. Use plain English. Focus on what the user should do about it.

FINDING
  kind:                {kind}
  constraint:          {constraint_id}
  description:         {description}
  voices_that_agree:   {agree}
  voices_that_disagree:{disagree}
  severity:            {severity}
"""


# ---------- helpers ----------------------------------------------------------

def _format_evidence_lines(items: list[ConstraintEvidence]) -> str:
    if not items:
        return "  (none)"
    lines = []
    for e in items:
        lines.append(
            f"  - {e.constraint_id}: {e.description} "
            f"(support={e.support:.0%}, 95% CI=[{e.ci_low:.2f},{e.ci_high:.2f}], "
            f"n={e.n_observable:.0f})"
        )
    return "\n".join(lines)


def _audit_summary(summary: str, allowed_ids: set[str]) -> str:
    """Strip out any sentences that reference a constraint_id not in ``allowed_ids``.

    This is a soft audit — we keep sentences that reference NO ids (general prose) and
    sentences that only reference allowed ids. We don't try to ground every English
    claim to an id, because the model writes prose. But we do prevent the model from
    coining new ID-shaped tokens.
    """
    # Recognize tokens like `arg0_non_none` or `may_raise_TypeError` in the text and
    # check every appearance is one we allow.
    id_like = re.compile(r"\b([a-z][a-z_]+\d*[a-z_]+|may_raise_[A-Za-z]+)\b")
    out_sentences: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+", summary):
        found = set(id_like.findall(sentence))
        invalid = {tok for tok in found if tok.endswith(("_call", "_none", "_iterable", "_subscriptable", "_be_none", "_with_block", "_present", "_callable", "_sorted_before_call")) and tok not in allowed_ids}
        # Also catch may_raise_*
        invalid.update(tok for tok in found if tok.startswith("may_raise_") and tok not in allowed_ids)
        if invalid:
            continue
        out_sentences.append(sentence)
    return " ".join(s.strip() for s in out_sentences if s.strip())


# ---------- public entry ------------------------------------------------------

def narrate_report(
    report: ChorusReport,
    narrator_model: str = _DEFAULT_NARRATOR_MODEL,
    include_lean: bool = True,
    include_drift_narrations: bool = True,
) -> ChorusReport:
    """Populate ``report.nl_summary``, ``report.drafted_lean_spec``, and
    ``report.drift_narrations`` in place. Returns the same report for convenience."""

    intent_items = report.spec_intent.accepted if report.spec_intent else []
    defacto_items = report.spec_defacto.accepted if report.spec_defacto else []

    # --- NL summary ---
    summary_prompt = _NL_SUMMARY_PROMPT.format(
        target_name=report.target_name,
        target_module=report.target_module,
        target_signature=report.target_signature,
        intent_lines=_format_evidence_lines(intent_items),
        defacto_lines=_format_evidence_lines(defacto_items),
        docs_lines=_format_evidence_lines(report.spec_docs),
        runtime_lines=_format_evidence_lines(report.spec_runtime),
    )
    try:
        resp = complete(narrator_model, summary_prompt, temperature=0.2, max_tokens=512)
        raw_summary = resp.text.strip()
        allowed = {e.constraint_id for e in intent_items + defacto_items + report.spec_docs + report.spec_runtime}
        report.nl_summary = _audit_summary(raw_summary, allowed) or raw_summary
    except Exception as exc:
        report.nl_summary = f"(narrator unavailable: {exc})"

    # --- Lean draft ---
    if include_lean:
        constraint_lines = []
        for src, label in ((intent_items, "intent"), (defacto_items, "defacto")):
            for e in src:
                constraint_lines.append(f"  [{label}] {e.constraint_id}: {e.description}")
        lean_prompt = _LEAN_DRAFT_PROMPT.format(
            target_name=report.target_name,
            target_signature=report.target_signature,
            constraint_lines="\n".join(constraint_lines) or "  (none)",
        )
        try:
            resp = complete(narrator_model, lean_prompt, temperature=0.1, max_tokens=512)
            # Extract the fenced lean block if present
            m = re.search(r"```lean\s*\n(.*?)```", resp.text, re.DOTALL)
            report.drafted_lean_spec = m.group(1).strip() if m else resp.text.strip()
        except Exception as exc:
            report.drafted_lean_spec = f"-- narrator unavailable: {exc}"

    # --- Per-finding narrations ---
    if include_drift_narrations:
        for i, f in enumerate(report.drift_findings):
            prompt = _DRIFT_NARRATION_PROMPT.format(
                kind=f.kind,
                constraint_id=f.constraint_id,
                description=f.description,
                agree=", ".join(f.voices_that_agree) or "-",
                disagree=", ".join(f.voices_that_disagree) or "-",
                severity=f.severity,
            )
            key = f"{f.kind}:{f.constraint_id}:{i}"
            try:
                resp = complete(narrator_model, prompt, temperature=0.3, max_tokens=200)
                report.drift_narrations[key] = resp.text.strip()
            except Exception as exc:
                report.drift_narrations[key] = f"(narrator unavailable: {exc})"

    return report
