"""Baseline specification recovery methods, for comparison against Chorus.

A reviewer's first question about any recovery technique is "compared to what?".
We implement the three alternatives a skeptic would reach for:

  DOCSTRING   Read the documentation. The zero-cost baseline, and the one most
              developers actually use. Upper-bounded by whatever the author wrote down.
  LLM_DIRECT  Ask a large language model for the contract, given the signature and
              docstring. The obvious 2026 approach, and the strongest baseline: it
              carries the model's entire pretraining memory of this API.
  CONSENSUS_U Chorus with every caller weighted equally -- the ablation that isolates
              what the L1.5 trust model actually contributes.

All arms emit a boolean verdict over the SAME scored constraint universe, so they are
scored identically against the runtime oracle's ground truth.

Scored universe: every constraint the oracle decided definitively (True or False),
minus `argN_present`. Arity is excluded on principle, not convenience -- it is
satisfied by every syntactically valid call site, so it carries no discriminative
information and including it would inflate all four arms alike.
"""
from __future__ import annotations

import importlib
import inspect
import json
import re
from dataclasses import dataclass

from chorus.docstring_spec import parse_docstring

TRIVIAL = re.compile(r"^arg\d+_present$")


def scored_universe(oracle_results: list[dict]) -> dict[str, bool]:
    """(constraint_id -> ground truth) for the constraints this target decided."""
    return {r["constraint_id"]: r["holds"] for r in oracle_results
            if r["holds"] is not None
            and r["constraint_id"] != "*"
            and not TRIVIAL.match(r["constraint_id"])}


# --------------------------------------------------------------------------- #
# Arm 1 -- documentation only
# --------------------------------------------------------------------------- #
def _docstring_of(qualified: str) -> str | None:
    mod, _, name = qualified.rpartition(".")
    return inspect.getdoc(getattr(importlib.import_module(mod), name))


def docstring_baseline(qualified: str, universe: list[str]) -> dict[str, bool]:
    doc = _docstring_of(qualified) or ""
    claimed = {ev.constraint_id for ev in parse_docstring(doc)}
    return {c: (c in claimed) for c in universe}


# --------------------------------------------------------------------------- #
# Arm 2 -- LLM asked directly
# --------------------------------------------------------------------------- #
_PROMPT = """You are a Python API contract analyst. For the function below, decide which \
of the listed contract properties hold.

Function: {qualified}
Signature: {sig}
Docstring:
\"\"\"{doc}\"\"\"

Properties to judge:
{props}

Property meanings:
- return_may_be_none: the function can return None for some valid input
- return_iterable: the returned object supports iteration
- return_subscriptable: the returned object supports indexing with []
- used_in_with_block: the returned object is a context manager (has __enter__/__exit__)
- arg0_sorted_before_call: the function's result depends on the first argument being sorted
- may_raise_TypeError / may_raise_ValueError / may_raise_KeyError / may_raise_OSError \
/ may_raise_AttributeError / may_raise_IndexError: the function raises that exception \
for some malformed input

Reply with ONLY a JSON object mapping every property name to true or false. No prose."""


def llm_direct_baseline(qualified: str, universe: list[str], llm_complete) -> dict[str, bool]:
    """`llm_complete` is a callable(prompt:str) -> str, injected so this stays testable."""
    mod, _, name = qualified.rpartition(".")
    fn = getattr(importlib.import_module(mod), name)
    try:
        sig = str(inspect.signature(fn))
    except (TypeError, ValueError):
        sig = "(builtin; signature unavailable)"
    doc = (_docstring_of(qualified) or "")[:1200]
    prompt = _PROMPT.format(qualified=qualified, sig=sig, doc=doc,
                            props="\n".join(f"- {c}" for c in universe))
    raw = llm_complete(prompt)
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        return {c: False for c in universe}
    try:
        parsed = json.loads(m.group(0))
    except json.JSONDecodeError:
        return {c: False for c in universe}
    return {c: bool(parsed.get(c, False)) for c in universe}


# --------------------------------------------------------------------------- #
# Arm 2b -- the LLM, deprived of the API's identity
# --------------------------------------------------------------------------- #
_BLIND_PROMPT = """You are a Python API contract analyst. Decide which of the listed \
contract properties hold for the function below. You have never seen this function \
before; judge only from its signature and documentation.

Signature: {name}{sig}
Docstring:
\"\"\"{doc}\"\"\"

Properties to judge:
{props}

Property meanings:
- return_may_be_none: the function can return None for some valid input
- return_iterable: the returned object supports iteration
- return_subscriptable: the returned object supports indexing with []
- used_in_with_block: the returned object is a context manager (has __enter__/__exit__)
- arg0_sorted_before_call: the function's result depends on the first argument being sorted
- may_raise_TypeError / may_raise_ValueError / may_raise_KeyError / may_raise_OSError \
/ may_raise_AttributeError / may_raise_IndexError: the function raises that exception \
for some malformed input

Reply with ONLY a JSON object mapping every property name to true or false. No prose."""

# Identifiers that would let the model recognise the API by name rather than reason
# about it. The docstring is KEPT: the point is to simulate an undocumented-to-the-model
# API that is nonetheless as well documented as the standard library, which is the
# situation for proprietary code -- not to starve the model of information.
_IDENT_SCRUB = re.compile(
    r"\b(re|json|ast|struct|random|socket|subprocess|itertools|bisect|heapq|tempfile|"
    r"os|shutil|copy|inspect|match|search|fullmatch|loads|dumps|literal_eval|unpack|"
    r"sample|gethostbyname|check_output|run|groupby|bisect_left|insort|heappush|heappop|"
    r"NamedTemporaryFile|mkdtemp|makedirs|rmtree|deepcopy|getmodule|which)\b",
    re.IGNORECASE)


def llm_blind_baseline(qualified: str, universe: list[str], llm_complete) -> dict[str, bool]:
    """Same model, same docstring, but the function's IDENTITY is removed.

    LLM_DIRECT is evaluated on standard-library functions, which any large model has
    memorised. That makes its score an upper bound that will not transfer to the
    proprietary, internal APIs where contract recovery is actually needed. This arm
    separates recall from reasoning: the signature and documentation are unchanged, only
    the names that let the model identify the API are scrubbed. A large drop here means
    the direct arm was reciting rather than inferring.
    """
    mod, _, name = qualified.rpartition(".")
    fn = getattr(importlib.import_module(mod), name)
    try:
        sig = str(inspect.signature(fn))
    except (TypeError, ValueError):
        sig = "(arg0, arg1=None)"
    doc = _IDENT_SCRUB.sub("f", (_docstring_of(qualified) or "")[:1200])
    sig = _IDENT_SCRUB.sub("x", sig)
    prompt = _BLIND_PROMPT.format(name="f", sig=sig, doc=doc,
                                  props="\n".join(f"- {c}" for c in universe))
    raw = llm_complete(prompt)
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        return {c: False for c in universe}
    try:
        parsed = json.loads(m.group(0))
    except json.JSONDecodeError:
        return {c: False for c in universe}
    return {c: bool(parsed.get(c, False)) for c in universe}


# --------------------------------------------------------------------------- #
# Scoring
# --------------------------------------------------------------------------- #
@dataclass
class Score:
    arm: str
    tp: int = 0
    fp: int = 0
    fn: int = 0
    tn: int = 0

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if (self.tp + self.fp) else 0.0

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if (self.tp + self.fn) else 0.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if (p + r) else 0.0

    @property
    def accuracy(self) -> float:
        n = self.tp + self.fp + self.fn + self.tn
        return (self.tp + self.tn) / n if n else 0.0

    def add(self, predicted: bool, actual: bool) -> None:
        if predicted and actual:
            self.tp += 1
        elif predicted and not actual:
            self.fp += 1
        elif not predicted and actual:
            self.fn += 1
        else:
            self.tn += 1
