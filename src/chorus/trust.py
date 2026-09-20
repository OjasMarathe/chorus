"""L1.5 — Caller trust scoring.

Each call site receives two scalar weights:

  * ``w_intent``  — how much this caller reflects the *designed* intent of the function.
                    Favored by: internal callers (same package), tests, typed code,
                    callers without defensive hedging.

  * ``w_defacto`` — how much this caller reflects how the function is *actually relied on*.
                    Favored by: external callers, callers in heavily-reused modules,
                    recent callers, production (non-test) callers.

These two axes are deliberately INDEPENDENT and asymmetric — tests inform intent,
external production code informs defacto. A single scalar "trust" would collapse the
exact distinction that lets Chorus surface intent-vs-defacto drift.

The composition is a transparent weighted sum of normalized signals — no learning,
no LLM. The formula is published in the report so it's auditable.
"""
from __future__ import annotations

import ast
import re
from functools import lru_cache
import subprocess
from pathlib import Path

from .types import CallSiteFeatures, CallSiteWithTrust


# --- per-file signal extractors -----------------------------------------------

_TEST_PATH_RE = re.compile(r"(?:^|/)(tests?|test_.*\.py|.*_test\.py|conftest\.py)(?:/|$)", re.IGNORECASE)


def _is_test_code(file_path: str) -> bool:
    """Heuristic: does this file look like test code based on its path?"""
    p = Path(file_path)
    if any(part in {"tests", "test"} for part in p.parts):
        return True
    name = p.name
    if name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py":
        return True
    return False


def _is_internal_caller(file_path: str, target_package_root: Path | None) -> bool:
    """True iff the caller file lives inside the target function's package.

    If ``target_package_root`` is None (e.g. we're mining calls to a stdlib function
    like ``itertools.groupby``), every caller in the corpus is "external" by definition,
    so we return False uniformly.
    """
    if target_package_root is None:
        return False
    try:
        Path(file_path).resolve().relative_to(target_package_root.resolve())
        return True
    except (ValueError, RuntimeError):
        return False


def _has_type_annotations(file_path: str) -> bool:
    """True iff the file contains at least one function with PEP 484 annotations."""
    import warnings
    try:
        src = Path(file_path).read_text(encoding="utf-8", errors="replace")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(src)
    except (OSError, SyntaxError, ValueError):
        return False
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.returns is not None:
                return True
            if any(a.annotation is not None for a in node.args.args):
                return True
    return False


@lru_cache(maxsize=200_000)
def _git_mtime(file_path: str) -> float | None:
    """Last commit time of the file in seconds, or None if not in git.

    Memoized: a single file typically hosts many call sites, and each lookup is a
    subprocess. `--follow` is deliberately omitted -- rename detection costs far more
    than it is worth for a recency proxy.

    IMPORTANT LIMITATION. The study corpus is cloned with `--depth 1`, so each working
    tree contains exactly one commit and every file in a repository reports the SAME
    timestamp. Within a project the recency term is therefore constant and cannot
    discriminate between callers; across projects it encodes little more than when each
    repository was last pushed. We report this in Threats to Validity and quantify the
    term's (non-)contribution in the weighting ablation rather than quietly relying on it.
    """
    try:
        out = subprocess.run(
            ["git", "log", "-1", "--format=%at", "--", file_path],
            capture_output=True, text=True, cwd=str(Path(file_path).parent), timeout=5,
        )
        if out.returncode == 0 and out.stdout.strip():
            return float(out.stdout.strip())
    except (subprocess.SubprocessError, ValueError, FileNotFoundError):
        pass
    return None


# --- module popularity --------------------------------------------------------

@lru_cache(maxsize=512)
def _inbound_degree_cached(corpus_root_str: str) -> tuple[tuple[str, int], ...]:
    """Memoized wrapper: the degree map depends only on the repository contents, but the
    study scores each repository once per target (26 targets x 160 repositories), so
    recomputing it walked every corpus file thousands of times."""
    return tuple(_compute_module_inbound_degree_uncached(Path(corpus_root_str)).items())


def compute_module_inbound_degree(corpus_root: Path) -> dict[str, int]:
    return dict(_inbound_degree_cached(str(corpus_root)))


def _compute_module_inbound_degree_uncached(corpus_root: Path) -> dict[str, int]:
    """For each .py file in the corpus, count how many OTHER files import its module.

    Module-name comparison is intentionally coarse (basename without .py). It's a rough
    popularity proxy, not a precise import graph.
    """
    files = [p for p in corpus_root.rglob("*.py")
             if not any(part in p.parts for part in ("__pycache__", ".venv", "venv", ".git"))]
    module_names = {p: p.stem for p in files}

    # Count imports.
    counts: dict[str, int] = {name: 0 for name in set(module_names.values())}
    for p in files:
        try:
            src = p.read_text(encoding="utf-8", errors="replace")
            tree = ast.parse(src)
        except (OSError, SyntaxError, ValueError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    base = alias.name.split(".")[-1]
                    if base in counts and base != p.stem:  # don't count self
                        counts[base] += 1
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    base = node.module.split(".")[-1]
                    if base in counts and base != p.stem:
                        counts[base] += 1

    # Return as path -> degree
    return {str(p): counts[name] for p, name in module_names.items()}


# --- composition --------------------------------------------------------------

# Reference point for "recent": one year ago, in seconds before the most recent file.
_RECENCY_HALF_LIFE_S = 365.0 * 24 * 3600


# Whether w_defacto includes its recency term. DEFAULT OFF, deliberately.
#
# The study corpus is shallow-cloned (`git clone --depth 1`), so each working tree holds
# exactly one commit and every file in a repository reports an identical commit time. We
# verified this directly: across 30 distinct files in each of pallets/click, psf/black and
# biopython/biopython, `git log -1` yields exactly ONE distinct timestamp per repository.
# The term therefore cannot discriminate between callers within a project, and between
# projects it encodes only when each repository was last pushed -- a project-level nuisance
# variable, not a property of the caller. Leaving it enabled would inject repo-level noise
# into a caller-level weight while appearing to contribute information.
#
# It stays implemented, and switchable, so the ablation can report the effect either way
# instead of us asserting that it does not matter.
USE_RECENCY_TERM = False


def _normalize_recency(mtime: float | None, max_mtime: float) -> float:
    """Map mtime to [0, 1] with exponential decay; None → 0.5 (unknown)."""
    if mtime is None:
        return 0.5
    age = max(0.0, max_mtime - mtime)
    # 0 age → 1.0, one half-life → 0.5, exponential decay
    import math
    return math.exp(-age * math.log(2) / _RECENCY_HALF_LIFE_S)


def _normalize_popularity(degree: int, max_degree: int) -> float:
    """Map inbound degree to [0, 1] via log-scaling (popularity is fat-tailed)."""
    if max_degree <= 0:
        return 0.0
    import math
    return math.log1p(degree) / math.log1p(max_degree)


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def score_call_sites(
    sites: list[CallSiteFeatures],
    corpus_root: Path,
    target_package_root: Path | None = None,
    use_recency: bool | None = None,
) -> list[CallSiteWithTrust]:
    """Annotate every call site with (w_intent, w_defacto) and the inputs used.

    The weighting formula (deliberately transparent):

        w_intent  = 1.0
                    + 0.5 * is_internal_caller
                    + 0.3 * has_type_annotations
                    + 0.4 * is_test_code
                    - 0.3 * in_try_block
                    clamped to [0.1, 3.0]

        w_defacto = 1.0
                    + 0.5 * (not is_internal_caller)
                    + 0.3 * normalized_popularity
                    + 0.2 * normalized_recency   [disabled by default;
                                                  see USE_RECENCY_TERM]
                    - 0.4 * is_test_code
                    clamped to [0.1, 3.0]
    """
    if not sites:
        return []
    if use_recency is None:
        use_recency = USE_RECENCY_TERM

    # Pre-compute corpus-level signals.
    popularity = compute_module_inbound_degree(corpus_root)
    max_degree = max(popularity.values(), default=0)

    # Build per-file caches (avoid recomputing for the same file).
    file_cache: dict[str, dict] = {}
    mtimes_seen: list[float] = []

    def _file_signals(fp: str) -> dict:
        if fp not in file_cache:
            # Only pay for the git subprocess when the recency term is actually in use.
            # With USE_RECENCY_TERM off (the default -- see its rationale above) the
            # timestamp is never read, and fetching it for every distinct file in a
            # 56,000-file corpus dominated the study's runtime for no effect on any result.
            mt = _git_mtime(fp) if use_recency else None
            if mt is not None:
                mtimes_seen.append(mt)
            file_cache[fp] = {
                "is_test_code": _is_test_code(fp),
                "is_internal_caller": _is_internal_caller(fp, target_package_root),
                "has_type_annotations": _has_type_annotations(fp),
                "git_mtime": mt,
                "module_inbound_degree": popularity.get(fp, 0),
            }
        return file_cache[fp]

    # First pass: warm the cache so we know the max mtime for normalization.
    for s in sites:
        _file_signals(s.file_path)
    max_mtime = max(mtimes_seen) if mtimes_seen else 0.0

    out: list[CallSiteWithTrust] = []
    for s in sites:
        f = _file_signals(s.file_path)
        pop = _normalize_popularity(f["module_inbound_degree"], max_degree)
        rec = _normalize_recency(f["git_mtime"], max_mtime)
        in_try = int(s.in_try_block)
        is_test = int(f["is_test_code"])
        is_internal = int(f["is_internal_caller"])
        has_types = int(f["has_type_annotations"])

        w_intent = _clamp(
            1.0
            + 0.5 * is_internal
            + 0.3 * has_types
            + 0.4 * is_test
            - 0.3 * in_try,
            lo=0.1, hi=3.0,
        )
        w_defacto = _clamp(
            1.0
            + 0.5 * (1 - is_internal)
            + 0.3 * pop
            + (0.2 * rec if use_recency else 0.0)
            - 0.4 * is_test,
            lo=0.1, hi=3.0,
        )

        out.append(CallSiteWithTrust(
            features=s,
            is_test_code=bool(f["is_test_code"]),
            is_internal_caller=bool(f["is_internal_caller"]),
            module_inbound_degree=f["module_inbound_degree"],
            has_type_annotations=bool(f["has_type_annotations"]),
            exception_handler_depth=int(s.in_try_block),  # depth=1 if in try, 0 otherwise
            caller_mtime=f["git_mtime"],
            w_intent=w_intent,
            w_defacto=w_defacto,
        ))
    return out
