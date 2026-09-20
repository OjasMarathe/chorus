"""Inferential statistics for the Chorus study.

The hackathon version reported bare proportions with Wilson intervals. A research
track reviewer will additionally ask, for every comparison we claim:

  1. Is the difference significant?      -> Fisher's exact test (exact, no large-sample
                                            approximation, valid for our small cells)
  2. How big is it?                      -> risk difference with CI, and Cohen's h
                                            (arcsine effect size for proportions)
  3. Did you correct for testing many
     constraints at once?                -> Benjamini-Hochberg FDR control

Implemented in pure Python (no SciPy dependency) so the artifact reproduces on a bare
interpreter; cross-checked against scipy.stats.fisher_exact in tests.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


# --------------------------------------------------------------------------- #
# Fisher's exact test
# --------------------------------------------------------------------------- #
def _hypergeom_pmf(a: int, b: int, c: int, d: int) -> float:
    """P(this exact table | fixed margins)."""
    n = a + b + c + d
    return (math.comb(a + b, a) * math.comb(c + d, c)) / math.comb(n, a + c)


def fisher_exact(a: int, b: int, c: int, d: int) -> float:
    """Two-sided Fisher's exact test on the 2x2 table [[a,b],[c,d]].

    Returns the p-value: the total probability of all tables (with the same margins)
    that are no more likely than the observed one. This is the standard two-sided
    convention and matches scipy.stats.fisher_exact.
    """
    if min(a, b, c, d) < 0:
        raise ValueError("counts must be non-negative")
    row1, row2 = a + b, c + d
    col1 = a + c
    n = row1 + row2
    if n == 0 or row1 == 0 or row2 == 0 or col1 == 0 or col1 == n:
        return 1.0

    observed = _hypergeom_pmf(a, b, c, d)
    tol = observed * (1 + 1e-9)          # guard against float ties
    lo = max(0, col1 - row2)
    hi = min(row1, col1)
    p = 0.0
    for a_i in range(lo, hi + 1):
        b_i, c_i, d_i = row1 - a_i, col1 - a_i, row2 - (col1 - a_i)
        pr = _hypergeom_pmf(a_i, b_i, c_i, d_i)
        if pr <= tol:
            p += pr
    return min(1.0, p)


# --------------------------------------------------------------------------- #
# Effect sizes
# --------------------------------------------------------------------------- #
def risk_difference(a: int, n1: int, c: int, n2: int) -> tuple[float, float, float]:
    """p1 - p2 with a 95% Wald CI on the difference. Returns (diff, lo, hi)."""
    if n1 == 0 or n2 == 0:
        return 0.0, 0.0, 0.0
    p1, p2 = a / n1, c / n2
    se = math.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
    return p1 - p2, (p1 - p2) - 1.96 * se, (p1 - p2) + 1.96 * se


def cohens_h(p1: float, p2: float) -> float:
    """Arcsine-transformed effect size for two proportions.

    Cohen's conventions: 0.2 small, 0.5 medium, 0.8 large. Preferred over raw
    percentage-point gaps because a 10pp gap near 0.5 and near 0.95 are not
    comparable effects.
    """
    return abs(2 * math.asin(math.sqrt(p1)) - 2 * math.asin(math.sqrt(p2)))


def interpret_h(h: float) -> str:
    return "negligible" if h < 0.2 else "small" if h < 0.5 else "medium" if h < 0.8 else "large"


# --------------------------------------------------------------------------- #
# Multiple comparisons
# --------------------------------------------------------------------------- #
@dataclass
class BHResult:
    label: str
    p: float
    q: float              # BH-adjusted p (FDR)
    significant: bool


def benjamini_hochberg(pvals: dict[str, float], alpha: float = 0.05) -> list[BHResult]:
    """Benjamini-Hochberg FDR control.

    We test one hypothesis per (target, constraint) pair, so the family is large and
    uncorrected p-values would be indefensible. BH controls the expected proportion of
    false discoveries at alpha, and is the standard choice when tests are positively
    dependent (which ours are: constraints on the same call sites).
    """
    items = sorted(pvals.items(), key=lambda kv: kv[1])
    m = len(items)
    if m == 0:
        return []
    # step-up: adjusted q_i = min over j>=i of (m/j)*p_j, enforced monotone
    qs: list[float] = [0.0] * m
    running = 1.0
    for i in range(m - 1, -1, -1):
        running = min(running, items[i][1] * m / (i + 1))
        qs[i] = min(1.0, running)
    return [BHResult(items[i][0], items[i][1], qs[i], qs[i] <= alpha) for i in range(m)]


# --------------------------------------------------------------------------- #
# Stratified analysis
# --------------------------------------------------------------------------- #
@dataclass
class MHResult:
    odds_ratio: float
    ci_low: float
    ci_high: float
    n_strata: int
    n_total: int
    chi2: float
    p: float


def mantel_haenszel(tables: list[tuple[int, int, int, int]]) -> MHResult:
    """Mantel-Haenszel pooled odds ratio over 2x2 tables, one per stratum.

    Each table is (a, b, c, d) = (exposed-yes, exposed-no, unexposed-yes, unexposed-no).

    Why this and not a pooled 2x2: a raw pooled rate is vulnerable to Simpson's paradox.
    If one project supplies most of the sites AND is unusual on both the exposure and the
    outcome, a pooled comparison can report an association that exists only between
    projects, not within any of them. Stratifying by project and pooling the WITHIN-project
    association answers the question we actually mean: holding the project fixed, does the
    exposure still predict the outcome?

    Returns the MH odds ratio with a Robins-Breslow-Greenland 95% CI and the
    MH chi-square test of the common odds ratio against 1.
    """
    num = den = 0.0
    n_total = 0
    # RBG variance accumulators
    sum_PR = sum_PS_QR = sum_QS = 0.0
    # MH chi-square accumulators
    sum_a = sum_ea = sum_va = 0.0
    used = 0

    for a, b, c, d in tables:
        n = a + b + c + d
        if n == 0 or (a + b) == 0 or (c + d) == 0 or (a + c) == 0 or (b + d) == 0:
            continue                      # stratum carries no information
        used += 1
        n_total += n
        num += a * d / n
        den += b * c / n
        P, Q, R, S = (a + d) / n, (b + c) / n, a * d / n, b * c / n
        sum_PR += P * R
        sum_PS_QR += P * S + Q * R
        sum_QS += Q * S
        sum_a += a
        sum_ea += (a + b) * (a + c) / n
        sum_va += ((a + b) * (c + d) * (a + c) * (b + d)) / (n * n * (n - 1)) if n > 1 else 0.0

    if used == 0 or den == 0 or num == 0:
        return MHResult(float("nan"), float("nan"), float("nan"), used, n_total, 0.0, 1.0)

    or_mh = num / den
    var_ln = (sum_PR / (2 * num ** 2)
              + sum_PS_QR / (2 * num * den)
              + sum_QS / (2 * den ** 2))
    se = math.sqrt(var_ln)
    lo = math.exp(math.log(or_mh) - 1.96 * se)
    hi = math.exp(math.log(or_mh) + 1.96 * se)

    chi2 = (abs(sum_a - sum_ea) - 0.5) ** 2 / sum_va if sum_va > 0 else 0.0
    return MHResult(or_mh, lo, hi, used, n_total, chi2, _chi2_sf_1df(chi2))


def _chi2_sf_1df(x: float) -> float:
    """Upper tail of the chi-square distribution with 1 df = erfc(sqrt(x/2))."""
    if x <= 0:
        return 1.0
    return math.erfc(math.sqrt(x / 2.0))
