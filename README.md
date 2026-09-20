# Chorus

> Do type annotations change behaviour, or merely reveal it?

**Chorus** is the measurement instrument behind an empirical study of *contract-respecting
behaviour* at the call site. Python's type annotations are unenforced at runtime: an
annotated function and an unannotated one behave identically when executed. So if
annotated code contains measurably fewer latent defects, that cannot be a property of the
annotations, it is a property of the developers who write them. And unlike a controlled
experiment on students, it is measurable at scale in code professional developers have
already shipped.

We mine **31,719 call sites** of **26 standard-library functions** from **160 popular
Python projects** (56,572 files) and ask, for each site, whether the caller discharges the
obligation its callee actually imposes.

---

## Headline findings

**Annotated callers guard far more often, and it survives every control we could apply.**

| Control | Mantel–Haenszel OR | 95% CI |
|---|---|---|
| pooled (confounded) | 5.60 | — |
| stratified by project | **3.17** | [1.99, 5.02] |
| stratified by project × callee | **3.25** | [1.90, 5.57] |
| excluding the two dominant projects | **3.59** | [2.19, 5.87] |

**It is monotone in annotation density**, which is harder for a confounder to produce than
a two-group difference:

| annotation density of the calling file | n | guard rate |
|---|---|---|
| none (0%) | 1,658 | 68.5% |
| low (1–33%) | 176 | 79.0% |
| medium (34–66%) | 118 | 89.8% |
| high (67–100%) | 602 | **96.8%** |

Cochran–Armitage trend *p* = 6.5e-48; within-project pooled *z* = 6.06 across the 14
projects with sites in more than one bin.

**It is not simply tooling, but tooling matters.** Among the 51 projects that run no type
checker in CI the effect persists (OR = 2.09, [1.15, 3.80]); enforcement roughly triples
it (OR = 5.88), and without strict-mode configuration it is no longer demonstrable
(OR = 1.53, [0.82, 2.87]).

**It is not merely a proxy for documentation**, but documentation is an independent signal
of its own, stronger in unannotated files (OR = 4.70, [3.20, 6.90]). The defensible
reading is that annotation is **one observable marker of a broader diligence**, not a
cause.

**Practical consequence:** combining guard rates with a hand triage of 180 flagged sites,
unannotated callers carry **3.8×** the latent-crash density (95% CrI [2.6, 5.8]) —
21.7 versus 5.7 genuine crashes per 100 relevant call sites.

## A methodological finding for repository mining

Two of the 160 projects (one a **fork** of the other, a lineage shallow cloning hides)
contribute **68%** of all flagged sites. Their `_real_extract` methods re-match a
`_VALID_URL` the framework has already matched, so they are safe by construction and
invisible to intra-procedural analysis. Triaged separately: **12.5% reachable in those
projects versus 66.7% elsewhere** (Fisher's exact *p* = 2.0e-5, Cohen's *h* = 0.83).

Worse, one signal **reverses sign**. Test-code membership looks *more* careful pooled
(79% vs 75%) and is 3.3× *less* careful within projects (OR = 0.30, [0.20, 0.43]). That is
a textbook Simpson's paradox in real repository data.

> Aggregate API-misuse rates computed over a multi-project corpus without stratification
> can be statements about one project's architecture. We suggest mining studies publish
> the per-project distribution and a stratified estimate alongside any pooled rate.

## Negative results we report rather than bury

- **Caller consensus is a poor specification-recovery mechanism** (R = 0.229) and loses
  to an LLM baseline reading only the signature and docstring (F1 0.338 vs 0.791).
- **Trust-weighting callers does nothing** (0.674 vs 0.682 unweighted, *q* = 1.0). A
  recency term was inert because shallow clones give every file in a repo one timestamp.
- **Our own motivating premise was wrong.** We called documentation "nearly silent" on the
  strength of a regex parser reaching R = 0.146; an LLM reads R = 0.708 from the *same*
  docstrings with the API identity scrubbed. The contract was there; our parser could not
  read it.
- **Inter-rater validation failed, informatively.** With the deciding criterion supplied, a
  second rater agreed perfectly (κ = 1.00) — but that measures rubric reproducibility.
  Given only abstract definitions it labelled everything reachable (κ = 0.00). Judging
  "safe by construction" needs invariants outside the shown code, which is precisely the
  deficit that makes an intra-procedural detector flag these sites at all.

---

## How ground truth is established

A study of whether callers respect obligations must know what the obligations *are*.
Hand-written specifications would encode our own beliefs about the contracts we then claim
to measure, so `src/chorus/oracle.py` determines each contract **by executing the callee**:

| Constraint | Decision procedure |
|---|---|
| nullable return | call with a semantically failing input; observe `None` |
| exception contract | several malformed inputs; union of types in each exception's MRO |
| ordering precondition | differential: compare `f(sorted(xs))` with `f(perm(xs))` over 5 permutations |
| resource lifecycle / iterability | protocol inspection of a valid call's result |

This yields **71 mechanically proven constraints** over 26 targets. Seven, where probing
would need network access or destructive operations, are marked *undetermined* and
excluded rather than guessed.

No language model produces any number in the study. Every constraint and classification is
computed by deterministic analysis or by executing the callee; the model appears only as a
baseline to be measured against.

## Reproducing the study

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python3 scripts/mine_github_corpus.py        # clone 160 repos, mine 31,719 call sites (~5 GB)
python3 scripts/build_ground_truth.py        # probing oracle -> 71 proven constraints
python3 scripts/mine_ci_typecheck.py         # per-project checker configuration

python3 scripts/analyze_typing_stratified.py # RQ1: pooled vs stratified odds ratios
python3 scripts/analyze_dose_response.py     # RQ1: monotone gradient + trend test
python3 scripts/analyze_care_signals.py      # RQ1: all signals x all facets, BH-corrected
python3 scripts/analyze_ci_enforcement.py    # is it the checker, or the developer?
python3 scripts/analyze_docstring_confound.py# is annotation a proxy for documentation?
python3 scripts/analyze_risk_density.py      # latent crashes per 100 sites (Monte Carlo)
python3 scripts/run_baseline_comparison.py   # RQ4: oracle vs docstrings vs LLM vs consensus

python3 scripts/verify_paper_numbers.py      # re-derive every headline number; non-zero exit on drift
```

Manual triage is reproducible too: `scripts/sample_for_labeling.py` draws the seeded
samples, and the labels, per-site reasons and seeds are in `evals/runs/real/labeling/`.

## Layout

| Path | Contents |
|---|---|
| `src/chorus/harvester.py` | AST call-site harvester (import-aware, bounded variable tracking) |
| `src/chorus/oracle.py` | Runtime probing oracle — contract ground truth |
| `src/chorus/facets.py` | Single source of truth for every facet predicate |
| `src/chorus/stats.py` | Wilson, Fisher's exact, Mantel–Haenszel, Cochran–Armitage, BH |
| `src/chorus/trust.py` | Per-caller attributes (annotation, tests, internality, popularity) |
| `src/chorus/aggregator.py` | Weighted Wilson aggregation; universal vs existential constraints |
| `src/chorus/baselines.py` | Docstring, LLM-direct and identity-scrubbed LLM baselines |
| `scripts/` | Mining, oracle, analyses, verification |
| `evals/runs/real/` | Manifest with commit SHAs, ground truth, all analysis output |
| `evals/runs/real/labeling/` | 180 triaged sites with labels, reasons and seeds |
| `tests/` | 45 tests, including negative controls on every detector fix |

## Statistical approach

Proportions carry Wilson 95% intervals. Comparisons use Fisher's exact test rather than a
χ² approximation. Stratified associations use Mantel–Haenszel with a
Robins–Breslow–Greenland interval; ordered trends use Cochran–Armitage. The family of
(facet, signal) tests is FDR-controlled with Benjamini–Hochberg. Effect sizes are risk
differences and Cohen's *h*. Implementations are pure Python, validated against
`scipy.stats` to 1e-9.

## Notes

The 160 cloned repositories (~4.8 GB) are not committed; `scripts/mine_github_corpus.py`
regenerates them from the pinned SHAs in `evals/runs/real/manifest.json`.

## License

MIT (see `LICENSE`).
