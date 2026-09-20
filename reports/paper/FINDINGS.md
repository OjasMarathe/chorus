# Chorus — consolidated findings for the SANER 2027 full paper

Every number below names the artifact that produced it, so each can be regenerated.
Numbers marked ⏳ are pending a running job.

---

## 1. Corpus (Section IV-A)

| Quantity | Value | Source |
|---|---|---|
| Repositories | 160 | `evals/runs/real/manifest.json` |
| Python files | 56,572 | manifest |
| Target functions | 26 | `scripts/corpus_config.py` |
| Contract facets | 6 | `TARGETS_BY_FACET` |
| Call sites mined | 31,719 | `evals/runs/real/mining_summary.json` |
| Median sites/target | 413 | mining_summary |

Scale-up vs the pilot: **957 → 31,719 sites (33×)**, 30 → 160 repositories.
Selection criteria are documented in `corpus_config.py` (popular, actively maintained,
stdlib-heavy; excludes tutorial/teaching repos and trees >200 MB) and were fixed
*before* any result was computed.

## 2. Objective ground truth (Section IV-B) — the key methodological move

Rather than hand-label the "true" contract, we **probe the real function** and let its
behaviour decide. `src/chorus/oracle.py` determines each constraint by:

| Constraint | Decision procedure |
|---|---|
| `return_may_be_none` | call with a semantically-failing input; observe `None` |
| `may_raise_X` | call with malformed input; `X` in the raised exception's MRO |
| `arg0_sorted_before_call` | differential: compare `f(sorted(xs))` with `f(perm(xs))` over 5 permutations |
| `return_iterable` / `return_subscriptable` / `used_in_with_block` | protocol inspection of a valid call's result |
| `argN_present` | arity boundary probe (**excluded from scoring**, see below) |

**66 constraints objectively proven across 26 targets**; 7 undetermined and marked as
such (network/destructive probes refused rather than guessed).
Scored universe = every constraint decided True **or** False, minus `argN_present` —
excluded on principle because every syntactically valid call satisfies it, so it carries
no discriminative information and would inflate all arms equally.
→ **132 (target, constraint) judgements over 20 targets.**

Artifact: `evals/runs/real/ground_truth.json`.

## 3. RQ1 — Recovery vs baselines (Section V-A)

| Arm | P | R | F1 | Acc |
|---|---|---|---|---|
| DOCSTRING (regex parser) | 0.875 | 0.146 | 0.250 | 0.682 |
| LLM_DIRECT (gpt-oss-120b) | **0.895** | **0.708** | **0.791** | **0.864** |
| LLM_BLIND (identity scrubbed) | 0.773 | 0.708 | 0.739 | 0.818 |
| CONSENSUS_U (unweighted) | 0.688 | 0.229 | 0.344 | 0.682 |
| CHORUS (trust-weighted) | 0.647 | 0.229 | 0.338 | 0.674 |

Fisher's exact vs CHORUS, BH-corrected: LLM_DIRECT q=1.6e-3 (**better**),
LLM_BLIND q=2.1e-2 (**better**), DOCSTRING q=1.0 (n.s.), CONSENSUS_U q=1.0 (n.s.).

### Three results here are bad for our original thesis, and all three must be reported

**(i) Caller consensus is a weak recovery mechanism.** CHORUS recovers 22.9% of the
constraints the oracle proves (R=0.229), and loses to an LLM significantly. At 31,719
call sites this is not a power problem. The ecosystem's aggregate behaviour simply does
not encode most of a function's contract in a form static caller analysis can read.

**(ii) The trust weighting does nothing — and is very slightly harmful.**
CHORUS (0.674) vs CONSENSUS_U (0.682): q=1.0, Cohen's h=0.016. Combined with the
inert recency term (§5.2) and the signal-separation result (§5.3), the L1.5 layer has
now failed to justify itself on three independent measurements.

**(iii) Our headline motivation was wrong.** We claimed documentation is "nearly silent"
because our regex parser reached R=0.146. But LLM_BLIND — the *same model reading the
same docstrings* with the API's identity scrubbed — reaches **R=0.708 on identical
text**. The contract is in the documentation; our parser could not read it. The honest
claim is therefore *not* "docs are silent" but:

> Pattern-based docstring extraction recovers 15% of the contracts that a language model
> recovers 71% of from the very same text.

**The blinding experiment also refuted our own hypothesis.** We predicted LLM_DIRECT's
strength was memorised API knowledge that would collapse under blinding. Recall did not
move at all (TP=34 in both arms; only 10 of 132 predictions differed, all extra false
positives). The model is *reading*, not reciting. We report this as a failed prediction.

## 3b. RQ-signal — which caller property predicts care (re-run, full corpus)

| Property | group | n | guard rate | 95% CI |
|---|---|---|---|---|
| type annotations | annotated | 708 | **92%** | [0.89, 0.93] |
| | unannotated | 1,627 | 68% | [0.66, 0.70] |
| | **risk difference** | | **+24pp** | near-disjoint |
| test membership | test code | 395 | 78% | [0.74, 0.82] |
| | production | 1,940 | 74% | [0.72, 0.76] |
| | **risk difference** | | +4pp | **overlapping — null** |

Typing replicates and strengthens (pilot: 86% vs 54%). **The pilot's "test membership
points the wrong way" finding (−17pp) did NOT replicate** — at 12× the sample it is +4pp
with overlapping intervals, i.e. null. We report the pilot claim as retracted.

Significance: Fisher's exact on each arm's correct/incorrect counts vs CHORUS,
Benjamini–Hochberg corrected (`src/chorus/stats.py`, validated against
`scipy.stats.fisher_exact` to 1e-9 on four tables).

## 4. RQ2 — Defect detection, and the finding that reframes it (Section V-B/C)

### 4a. Raw rate
Of call sites that dereference a `re.match`/`re.search`/`re.fullmatch` result,
**24.2% carry no None-guard** (585 / 2,417; guard rate 75.8%, 95% CI [0.740, 0.775]).
Replicates the pilot's 21% on a **13× larger** population (n=186 → 2,417).

The rate fell monotonically as manual triage exposed guard idioms the detector had not
modelled. Reporting the progression matters more than reporting the endpoint, because it
shows the number is bounded by detector completeness, not by the phenomenon:

| Detector state | n | unguarded |
|---|---|---|
| pilot corpus (30 repos) | 186 | 21.0% |
| 160 repos, before triage | 2,334 | 28.7% |
| + `assert m` guard | 2,335 | 26.0% |
| + `bool(m)`, unittest assertions, enclosing `try` | 2,417 | **24.2%** |

### 4b. The raw rate is not a defect rate — manual triage
Three rounds of triage, **180 hand-labelled sites total**, protocol and labels published
in `evals/runs/real/labeling/`:

| Round | Sample | reachable | safe | guarded_alt | detector acc. |
|---|---|---|---|---|---|
| 1 (pre-fix, seed 20260919) | 60 | 35.0% | 56.7% | 8.3% | 91.7% |
| 2 (post-fix, seed 7717) | 60 | 26.7% | 73.3% | 0.0% | 100% |
| 3 (excl. youtube-dl, seed 4242) | 60 | **66.7%** | 21.7% | 11.7% | 88.3% |

Rounds 1 and 2 are statistically consistent (Fisher's exact p = 0.429).

### 4c. **The headline methodological finding**
`ytdl-org/youtube-dl` + `yt-dlp` account for **68.2% of the entire unguarded pool**
(399/585). Their `_real_extract` methods re-match `self._VALID_URL`, which the
extractor-dispatch framework has *already* matched — safe by construction, and invisible
to any intraprocedural analysis.

| Stratum | Sites | Reachable |
|---|---|---|
| youtube-dl / yt-dlp | 399 | 12.5% |
| All other 46 projects | 186 | **66.7%** (95% CI [0.541, 0.773]) |

Difference: **Fisher's exact p = 2.03e-05, Cohen's h = 0.825 (large)**.

Stratified estimate over the pool: **31.1% reachable → latent-crash rate 8.1%**.

> **Claim for the paper:** ecosystem-level API-misuse rates can be dominated by a single
> project's architectural idiom. A pooled rate computed over a multi-project corpus
> without per-project stratification is not an ecosystem property. This is a concrete
> methodological warning for the API-misuse-mining literature, which rarely stratifies.

### 4d. Detector defects the triage surfaced (and we fixed)
The triage is not only validation; it found four real guard idioms L1 did not model:

| Idiom | Example | Fixed in |
|---|---|---|
| `assert m` | `mo = re.match(...); assert mo; mo.group(1)` | `harvester.py` `_scan_variable_usage` |
| `bool(m) and m.group()` | short-circuit via `bool()` | `_is_truthiness_call` |
| `self.assertIsNotNone(m)` | unittest assertions | `_is_truthiness_call` |
| enclosing `try:` | AttributeError caught upstream | `guard_status` in the analysis |

The assert fix alone moved **62 of 669 flagged sites (9.3%)** to guarded — against the
8.3% the triage had predicted from the sample. That agreement is itself evidence the
triage protocol is calibrated. Regression tests: `tests/test_harvester.py` (45 pass,
including negative controls that unguarded sites stay unguarded).

## 5. Negative results we report rather than bury (Section V-D)

1. **The composite trust weighting did not replicate.** On real code the intent/defacto
   split does not separate constraint-respecting from constraint-violating callers, though
   it did on the curated pilot corpus.
2. **The recency term was inert.** The corpus is shallow-cloned (`--depth 1`), so every
   file in a repository carries one commit timestamp — verified directly: 30 distinct
   files in each of three repos yield exactly **one** distinct timestamp. Recency
   therefore cannot discriminate between callers within a project, and between projects
   encodes only push time. Now `USE_RECENCY_TERM = False` by default, switchable so the
   ablation can report it either way (`src/chorus/trust.py`).
3. **Type annotations separate; test membership points the wrong way.** Typed callers
   guard at 86% vs untyped 54% (+32pp, near-disjoint CIs); test-code callers guard
   *less* than production callers (−17pp). ⏳ to be re-run post-fix.

---

## 8. A correction to our own method: existential vs universal constraints

The first baseline run scored CHORUS at **P=R=F1=0.000**. That was not a coding slip but
a conceptual error in the decision rule, and it is worth reporting because it changes
what caller consensus even means.

The aggregator accepted a constraint when at least 60% of weighted callers supported it.
For an obligation that is fine: if a function requires sorted input, a caller that does
not sort is evidence against the requirement. But for a *possibility* it is exactly
backwards. Only ~37% of callers check `re.match`'s result for `None`. Under a majority
rule Chorus concludes that `re.match` never returns `None` — **inferring the contract
from the bug**, and rejecting a constraint its own runtime oracle proves true.

Nobody writes a `None`-check against a value that cannot be `None`. A guard is therefore
strong positive evidence; the absence of one is weak evidence, because that caller may
simply be wrong — which is the very defect class this paper reports. So the two kinds of
constraint need different tests:

| Mode | Constraints | Test | Rationale |
|---|---|---|---|
| universal | `arg0_sorted_before_call`, `used_in_with_block`, `return_iterable`, `return_subscriptable` | Wilson `ci_low ≥ 0.60` | an obligation every caller must discharge |
| existential | `return_may_be_none`, `may_raise_*` | Wilson `ci_low ≥ 0.05` | a possibility; a single deliberate guard is informative |

Implemented as `ConstraintTemplate.mode` (`src/chorus/constraints.py`) and honoured by
`aggregate_voice`. The uniform-majority rule is retained as a reportable ablation
(`--uniform-floor`), so the choice is visible rather than tuned away.

## 9. The LLM baseline, and the threat it creates

`LLM_DIRECT` (gpt-oss-120b, signature + docstring) scores **P=0.895, R=0.708, F1=0.791** —
far above documentation parsing. Taken at face value this undercuts the motivation: why
mine callers when a model already knows the contract?

The answer is that **our targets are standard-library functions, which is precisely what
a large model has memorised**, so the direct arm's score is an upper bound that will not
transfer to the internal, proprietary APIs where contract recovery is actually needed.
We cannot simply assert this, so we test it: the `LLM_BLIND` arm gives the same model the
same signature and the same docstring with only the API's *identity* scrubbed. If the
score holds up, the model was reasoning from the documentation and caller mining is hard
to justify for documented APIs. If it collapses, the direct arm was reciting.

⏳ result pending.

**This reframes the paper.** The contribution is not "we beat an LLM at contract
recovery" — it is an empirical study of how much of an API's contract is encoded in its
callers, plus two things an LLM structurally cannot do: tell you *which of your call
sites* violate the contract (§4), and reveal that a pooled misuse rate over a
multi-project corpus can be an artifact of one project's idiom (§4c).

---

## 6. RQ3 — Six contract facets (Section V-E)
`scripts/analyze_facets.py`; per-target observance with Wilson CIs, within-facet
heterogeneity by Fisher's exact with BH correction. ⏳ pending re-harvest.

## 7. Threats to validity — what we must state plainly

- **Project concentration** (§4c) — the dominant threat; addressed by stratification.
- **Single language / stdlib targets** — Python only; targets are standard-library
  functions, chosen for a stable, probe-able ground truth.
- **Author labelling** — the 180 triage labels are author-assigned; the protocol,
  the seeds, the sampled sites and the reasons are all published for re-labelling.
  Ties were resolved toward `safe`, making the reachable rate a lower bound.
- **Shallow clones** — no history; recency disabled (§5.2).
- **`assert` under `-O`** — assert-guarded sites are genuinely unguarded when Python runs
  optimised; we count them as guarded, again a conservative choice.
- **Oracle scope** — 7 constraints undetermined (unsafe to probe) and excluded, not guessed.


---

## 10. Reviewer-driven additions (round 2)

Two professors reviewed the 10-page draft. Their two substantive methodological challenges
were answerable with new experiments rather than with prose, and both changed what the
paper claims.

### 10a. Is the effect just a type checker coercing developers?
`scripts/mine_ci_typecheck.py` classifies each project by mining `.github/workflows`,
`.pre-commit-config.yaml`, `tox.ini`, `mypy.ini`, `pyproject.toml`, `pyrightconfig.json`.
Of 160 projects: **108 configure a checker, 89 run one in CI, 79 enable strict mode.**

| Stratum | Projects | Sites | MH OR | p |
|---|---|---|---|---|
| checker runs in CI | 64 | 735 | 5.88 [2.78, 12.43] | 2.7e-07 |
| **no checker in CI** | 51 | 1,826 | **2.09 [1.15, 3.80]** | 1.2e-02 |
| strict mode | 60 | 733 | 7.96 [3.72, 17.06] | 1.9e-10 |
| no strict mode | 55 | 1,828 | 1.53 [0.82, 2.87] | 0.21 |

**The effect persists where nothing enforces it** (CI excludes 1), so coercion is not the
mechanism — but enforcement roughly **triples** it, and without strict mode the effect is
not distinguishable from 1. The headline is a *mixture* of practice and tooling. This
qualifies the claim and is reported as such.

Stable detail: the annotated guard rate barely moves across strata (92.7 / 92.0 / 93.4 /
91.0%) while the unannotated rate sits near 68–71%. Enforcement changes the within-project
contrast, not the behaviour of annotated code.

### 10b. Is annotation a proxy for documentation diligence?
`scripts/analyze_docstring_confound.py`. Median docstring coverage is 0.10; split there.

| Effect of | Holding fixed | Sites | MH OR |
|---|---|---|---|
| annotation | project only | 2,554 | 3.09 [1.93, 4.92] |
| annotation | + well-documented | 1,279 | 2.04 [1.02, 4.07] |
| annotation | + poorly documented | 1,275 | 2.95 [1.38, 6.32] |
| documentation | + annotated | 895 | 2.84 [1.28, 6.29] |
| documentation | + unannotated | 1,659 | **4.70 [3.20, 6.90]** |

Annotation **survives** the control (both strata exclude 1), so it is not merely a proxy.
But documentation is an independent and in unannotated files *stronger* predictor. The
defensible claim is broader than the original hypothesis: a general diligence factor with
**two** cheap observable markers, neither reducible to the other.

### 10c. Inter-rater reliability — the attempt failed, informatively
Two runs bracket the problem:

| Rubric given to rater 2 | n | κ | What happened |
|---|---|---|---|
| full, incl. worked criteria | 56 | **1.000** | agreed on every site — but the rubric names the deciding criterion for the dominant class, so this measures *rubric reproducibility* |
| neutral, definitions only | 50 | **0.000** | labelled all 50 "reachable" — a degenerate rater with no variance |

Neither validates the triage, and the reason is the paper's own Section II: **deciding a
site is safe by construction requires an invariant established outside the shown code.**
A rater restricted to local context cannot make that judgement — which is exactly the
information deficit that makes an intra-procedural detector flag these sites at all.

We report this rather than the flattering κ=1.00. Validation needs a human expert with
repository access; the labels stay explicitly author-assigned.

### 10d. Textual corrections made
- **Figure 1 was a stale artifact** from the drift-detection draft ("L3 Drift detector",
  "L4 LLM narrator", "four voices", "draft Lean spec") — none of it in this paper.
  Replaced with `fig_pipeline.tex`, the actual measurement flow.
- **Figures were unreadable** because wide in-figure caption nodes inflated the bounding
  box to 364–460pt against a 252pt column, scaling all text to 55–69%. Captions moved to
  LaTeX; figures now scale 0.84–1.41×.
- **yt-dlp is a fork of youtube-dl** — stated explicitly; the idiom propagated by
  ancestry rather than arising twice.
- **52% of mined sites excluded** (flag semantics + aliasing degenerate) — surfaced in the
  main text and abstract, not a footnote.
- Table III caption now states OR<1 means *less* careful.
- Section VIII reframed as **RQ4**, motivating the oracle rather than floating free.
- LLM specs added (gpt-oss-120b, temperature 0, one request/target, prompts in package).
- Low-base-rate targets flagged as descriptive only.
- Title changed from a causal question to a descriptive claim.


---

## 11. Review round 3 — corrections and a discrepancy we found ourselves

### 11a. A third inconsistency the reviewers did not catch
Reviewer N2 flagged that Table V's baseline (OR 3.09, n 2,554) did not match Section V-B
(OR 3.17, n 966). Investigating it surfaced a **second, worse** problem they had not seen:
Table III reported OR **3.13** for nullable-return x annotations while Section V-B reported
**3.17** — two numbers for what a reader takes to be one quantity. Cause: each analysis
script carried its own copy of the "is this site relevant / did the caller guard"
predicate, and the copies had drifted.

Fixed structurally rather than by editing numbers: `src/chorus/facets.py` is now the single
source of truth, and all six analysis scripts import from it. After re-running,
**Table III and Section V-B both give OR 3.17 [1.99, 5.02], n=966.** Knock-on correction:
nullable x test-code moved 0.28 -> **0.30** [0.20, 0.43].

Table V's 3.09 remains different, legitimately: it draws from the docstring-computable
subset (30 strata, MH n=960 vs 32 strata, MH n=966). The caption now says so exactly.

### 11b. n-reporting was inconsistent across tables
Some tables reported the *input population*, others the *MH-informative n*. Every
stratified estimate now reports both, plus the stratum count. This also resolves N5: the
64+51=115 project counts are projects contributing nullable-return sites (45 of the 160
contribute none), and the informative strata are far fewer — 18, 14, 13, 19.

### 11c. Reviewer items addressed
| Item | Resolution |
|---|---|
| N1 abstract oversells enforcement | Abstract now carries **both** signals: persists at OR 2.09 without CI checker, **not demonstrable** without strict mode (1.53 [0.82, 2.87]) |
| N2 Table V mismatch | Caption states the exact population and reconciles 3.09 vs 3.17 |
| N3 multiplicity | Explicit statement: Tables IV/V are subgroup re-estimates of one established effect, not a new FDR family; reported with intervals, read accordingly |
| N4 joint control | Named as the first future-work item: three-way stratification or a clustered logistic model |
| N5 project counts | Footnote in caption explaining 115 and the strata/n distinction |
| Diligence framing earlier | Now the abstract's stated **central finding** |
| Lineage in MSR bullet | Intro bullet notes ancestry + that shallow cloning hides it |
| Directory stratification | Framed as a targeted call for replication |
| Inter-rater in abstract | "whose labels we were unable to validate with an independent rater" |
| Progression table | Restored as Table VI |

### 11d. Verification is now reproducible
`scripts/verify_paper_numbers.py` re-derives all 33 headline values from the JSON
artifacts, asserts the manuscript's claims, and confirms each value actually appears in
the LaTeX. **33/33 verified, 0 missing.** Non-zero exit on any drift. Run before every
submission.

### 11e. Title
**"Do Type Annotations Change Behaviour, or Merely Reveal It?"**
*A Stratified Study of Contract-Respecting Code in Open-Source Python*

A question, no numbers, and it names the exact thing the study cannot settle — which is
the honest framing the whole paper is built on.
