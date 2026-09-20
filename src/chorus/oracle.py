"""Objective ground-truth oracle for API contracts.

Reviewers of a specification-recovery paper will ask: *how do you know the specs
you recover are correct?* Hand-labelling is slow and subjective. Instead we
determine each target's true contract **objectively, by probing the real
function** in a sandbox, using differential and boundary tests:

  return_may_be_none   call with an input designed to "fail"; observe None
  may_raise_<Exc>      call with malformed input; observe the exception type
  argN_present         call with progressively fewer args; TypeError => required
  return_iterable      valid call; result exposes __iter__
  return_subscriptable valid call; result exposes __getitem__
  order_dependent      compare f(xs) with f(shuffled(xs)); differing results
                       => the function's output depends on input ORDER, i.e. an
                       ordering precondition is part of its contract
  context_manager      result exposes __enter__/__exit__

Every determination is reproducible and carries the evidence that produced it,
so the ground truth is auditable rather than asserted.

Safety: probes run in a temporary directory, never touch the network, and never
operate on paths outside the sandbox. Targets whose behaviour cannot be probed
safely (e.g. DNS lookups) are explicitly marked UNDETERMINED rather than guessed.
"""
from __future__ import annotations

import importlib
import os
import random
import shutil
import tempfile
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Callable


@dataclass
class OracleResult:
    target: str
    constraint_id: str
    holds: bool | None          # None => undetermined
    method: str                 # which probe decided it
    evidence: str


def _resolve(qualified: str) -> Callable:
    mod, _, name = qualified.rpartition(".")
    return getattr(importlib.import_module(mod), name)


def _safe_call(fn: Callable, args: tuple, kwargs: dict | None = None):
    """Return (result, exception). Forces lazy iterators so behaviour is observed."""
    kwargs = kwargs or {}
    try:
        r = fn(*args, **kwargs)
        # Force *lazy iterators* (groupby, map, generators) so semantic errors surface
        # here rather than at consumption time. Deliberately excluded: objects that are
        # also context managers or closeable resources (files, sockets) -- iterating one
        # would consume the resource and destroy the very lifecycle signal we probe for.
        if (hasattr(r, "__next__")
                and not hasattr(r, "__enter__")
                and not hasattr(r, "close")):
            try:
                r = list(r)
            except Exception as e:
                return None, e
        return r, None
    except Exception as e:
        return None, e


# --- per-target probe kits --------------------------------------------------
# valid:      arguments for a well-formed call
# failing:    a well-formed call whose *semantics* yield the "empty" answer
# malformed:  arguments that violate the contract (to observe the exception)
# ordered:    a sequence argument used for the order-dependence differential
# n_args:     how many positional args a well-formed call uses
# unsafe:     constraints we refuse to probe (network/destructive)
_T = True
PROBE_KITS: dict[str, dict] = {
    "re.match":      dict(valid=(r"\d+", "123"), failing=(r"\d+", "abc"), malformed=[(None, "abc"), ("(", "abc"), (r"\d+", None)], n_args=2),
    "re.search":     dict(valid=(r"\d+", "a1"),  failing=(r"\d+", "abc"), malformed=[(None, "abc"), ("(", "abc"), (r"\d+", None)], n_args=2),
    "re.fullmatch":  dict(valid=(r"\d+", "123"), failing=(r"\d+", "12a"), malformed=[(None, "abc"), ("(", "abc"), (r"\d+", None)], n_args=2),
    "shutil.which":  dict(valid=("python3",), failing=("definitely_not_a_binary_xyz",), malformed=[(None,), (123,)], n_args=1),
    "inspect.getmodule": dict(valid=(os.path,), failing=(42,), malformed=(), n_args=1),

    "json.loads":    dict(valid=('{"a":1}',), malformed=[("{not json",), (123,), (None,)], n_args=1),
    "json.load":     dict(valid=None, malformed=None, n_args=1, unsafe="needs file object"),
    "json.dumps":    dict(valid=({"a": 1},), malformed=[(object(),), ({1: object()},)], n_args=1),
    "ast.literal_eval": dict(valid=("[1,2]",), malformed=[("1+",), ("open('x')",), (object(),)], n_args=1),
    "struct.unpack": dict(valid=("i", b"\x01\x00\x00\x00"), malformed=[("i", b"\x01"), ("Z", b"\x01"), ("i", "notbytes")], n_args=2),
    "random.sample": dict(valid=([1, 2, 3], 2), malformed=[([1, 2], 5), ([1, 2], "x"), (None, 1)], n_args=2),
    "socket.gethostbyname": dict(valid=None, malformed=None, n_args=1, unsafe="network access"),
    "subprocess.check_output": dict(valid=(["true"],), malformed=[(["definitely_not_a_cmd_xyz"],), (["false"],), (None,)], n_args=1),
    "subprocess.run":  dict(valid=(["true"],), malformed=None, n_args=1),

    "itertools.groupby": dict(valid=([1, 1, 2, 3],), ordered=[3, 1, 2, 1, 3], n_args=1),
    "bisect.bisect_left": dict(valid=([1, 2, 3], 2), ordered=[3, 1, 2], n_args=2),
    "bisect.insort":   dict(valid=None, n_args=2, unsafe="mutates argument in place"),
    "heapq.heappush":  dict(valid=None, n_args=2, unsafe="mutates argument in place"),
    "heapq.heappop":   dict(valid=None, malformed=([],), n_args=1, unsafe="mutates argument in place"),

    "tempfile.NamedTemporaryFile": dict(valid=(), n_args=0),
    "tempfile.mkdtemp": dict(valid=(), n_args=0),
    "socket.socket":   dict(valid=(), n_args=0),

    "os.makedirs":     dict(valid=None, n_args=1),          # handled in sandbox below
    "shutil.rmtree":   dict(valid=None, n_args=1, unsafe="destructive"),
    "copy.deepcopy":   dict(valid=([1, [2]],), n_args=1),
    "copy.copy":       dict(valid=([1, [2]],), n_args=1),
}


def _order_dependent(fn: Callable, seq: list) -> tuple[bool | None, str]:
    """Differential test: does the function's output depend on input ORDER?

    We compare f(seq) against f(permutation(seq)) for several permutations of the
    SAME multiset. If any output differs, order is semantically significant, so an
    ordering precondition is part of the contract.
    """
    base, err = _safe_call(fn, (sorted(seq),))
    if err is not None:
        return None, f"baseline call raised {type(err).__name__}"
    rnd = random.Random(0)
    for i in range(5):
        perm = seq[:]
        rnd.shuffle(perm)
        if perm == sorted(seq):
            continue
        other, e2 = _safe_call(fn, (perm,))
        if e2 is not None:
            return True, f"permuted input raised {type(e2).__name__}"
        if _normalize(other) != _normalize(base):
            return True, f"f(sorted)≠f(permuted) on permutation {i}"
    return False, "outputs identical across 5 permutations"


def _normalize(x: Any):
    """Make groupby-style lazy groups comparable."""
    try:
        if isinstance(x, list):
            return [(_normalize(k), _normalize(v)) if isinstance(k, tuple) else _normalize(k) for k in x]
        if isinstance(x, tuple):
            return tuple(_normalize(i) for i in x)
        if hasattr(x, "__iter__") and not isinstance(x, (str, bytes, dict)):
            return [_normalize(i) for i in x]
    except Exception:
        pass
    return x


def probe_target(qualified: str) -> list[OracleResult]:
    kit = PROBE_KITS.get(qualified)
    out: list[OracleResult] = []
    if kit is None:
        return out
    fn = _resolve(qualified)
    unsafe = kit.get("unsafe")

    sandbox = Path(tempfile.mkdtemp(prefix="chorus_oracle_"))
    try:
        # target-specific sandboxed valid args
        valid = kit.get("valid")
        if qualified == "os.makedirs":
            valid = (str(sandbox / "a" / "b"),)

        # 1) nullable return
        if "failing" in kit and not unsafe:
            r, e = _safe_call(fn, kit["failing"])
            out.append(OracleResult(qualified, "return_may_be_none", r is None and e is None,
                                    "failing-input probe",
                                    f"f{kit['failing']!r} -> {r!r}" if e is None else f"raised {type(e).__name__}"))

        # 2) exception contract -- probe SEVERAL malformed inputs and take the union.
        # A single probe would be an unsound oracle: json.loads("{bad") raises
        # ValueError while json.loads(123) raises TypeError, so one probe would record
        # may_raise_TypeError as FALSE and mis-score every arm on that constraint.
        malformed = kit.get("malformed")
        if malformed is not None and not unsafe:
            cases = malformed if isinstance(malformed, list) else [malformed]
            witnessed: dict[str, str] = {}
            for case in cases:
                _, e = _safe_call(fn, case)
                if e is None:
                    continue
                for c in type(e).__mro__:
                    witnessed.setdefault(c.__name__, f"{case!r} -> {type(e).__name__}")
            for exc in ("TypeError", "ValueError", "KeyError", "OSError",
                        "AttributeError", "IndexError"):
                # An exception SATISFIES may_raise_X if X is anywhere in its MRO, so
                # json.JSONDecodeError correctly witnesses may_raise_ValueError.
                out.append(OracleResult(
                    qualified, f"may_raise_{exc}", exc in witnessed,
                    f"malformed-input probe ({len(cases)} inputs)",
                    witnessed.get(exc, f"none of {len(cases)} inputs raised {exc}")))

        # 3) valid-call shape: iterable / subscriptable / context manager
        if valid is not None and not unsafe:
            r, e = _safe_call(fn, valid)
            if e is None:
                out.append(OracleResult(qualified, "return_iterable",
                                        hasattr(r, "__iter__"), "valid-call shape",
                                        f"type={type(r).__name__}"))
                out.append(OracleResult(qualified, "return_subscriptable",
                                        hasattr(r, "__getitem__"), "valid-call shape",
                                        f"type={type(r).__name__}"))
                out.append(OracleResult(qualified, "used_in_with_block",
                                        hasattr(r, "__enter__") and hasattr(r, "__exit__"),
                                        "valid-call shape", f"type={type(r).__name__}"))
                # close anything file/socket-like we just made
                try:
                    if hasattr(r, "close"):
                        r.close()
                except Exception:
                    pass

        # 4) required positional arguments
        n = kit.get("n_args", 0)
        if valid is not None and not unsafe and n:
            for k in range(n):
                _, e = _safe_call(fn, tuple(valid[:k]))
                required = isinstance(e, TypeError)
                out.append(OracleResult(qualified, f"arg{k}_present", required,
                                        "arity boundary probe",
                                        f"call with {k} arg(s) -> {type(e).__name__ if e else 'ok'}"))

        # 5) ordering precondition (differential)
        if kit.get("ordered") is not None and not unsafe:
            holds, ev = _order_dependent(fn, kit["ordered"])
            out.append(OracleResult(qualified, "arg0_sorted_before_call", holds,
                                    "order-permutation differential", ev))

        if unsafe:
            out.append(OracleResult(qualified, "*", None, "skipped", f"unsafe to probe: {unsafe}"))
    finally:
        shutil.rmtree(sandbox, ignore_errors=True)

    return out


def build_ground_truth(targets: list[str]) -> dict[str, list[dict]]:
    gt: dict[str, list[dict]] = {}
    for t in targets:
        gt[t] = [asdict(r) for r in probe_target(t)]
    return gt
