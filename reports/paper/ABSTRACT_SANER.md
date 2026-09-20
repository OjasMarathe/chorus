# SANER 2027 — Research Track  ·  ABSTRACT DUE MON 21 SEP (TOMORROW)

## Title

**Annotated Callers Guard More: Type Annotations and
Contract-Respecting Behaviour at 31,719 Python Call Sites**

> Changed from the earlier question form. A reviewer noted the causal verb in
> "Do Type Annotations *Make* Callers More Careful?" was in tension with Section IX-A,
> which states plainly that direction is not established. The new title is descriptive of
> what was measured — annotated callers *do* guard more — and claims no mechanism.
> "Chorus" is retained as the name of the instrument inside the paper, not the study.

## Abstract (~235 words)

Type annotations are usually justified by what a checker can prove. We ask a different
and more directly empirical question: do annotated callers *behave* differently? Python's
annotations are unenforced at runtime, so any behavioural difference is a property of the
developers who write them, and is measurable in code that already exists.

We mine **31,719 call sites** of 26 standard-library functions from **160 popular Python
projects** (56,572 files) and record, for each site, whether the caller discharges the
contract obligation the callee actually imposes — established not by hand-labelling but by
probing the real function, using differential permutation tests, boundary probes and
multi-input malformed probes.

Annotated call sites guard a nullable result far more often than unannotated ones. The
association survives stratification by project (Mantel-Haenszel OR 3.17, 95% CI
[1.99, 5.02]), by project *and* callee (OR 3.25), and the removal of the two projects
that dominate the corpus (OR 3.59). It is **monotone in annotation density** — 68.5%,
79.0%, 89.8%, 96.8% across quartiles (trend p=6.5e-48; within-project z=6.06) — and it
generalises to a second contract facet, exception handling (OR 2.66). Combining guard
rates with a hand triage of 180 flagged sites, unannotated callers carry **3.8x**
(95% CrI [2.6, 5.8]) the latent-crash density of annotated ones.

We also show why such rates must be stratified: two of 160 projects contribute 68% of all
flagged sites, and test-code membership *reverses sign* between the pooled and
within-project analyses.

## Locked numbers

| Quantity | Value | Artifact |
|---|---|---|
| Call sites / repos / files | 31,719 / 160 / 56,572 | `mining_summary.json` |
| Targets / facets | 26 / 6 | `corpus_config.py` |
| Oracle-proven constraints | 71 | `ground_truth.json` |
| **Typing OR, project-stratified** | **3.17 [1.99, 5.02]**, p=5.8e-8 | `typing_stratified.json` |
| Typing OR, project x callee | 3.25 [1.90, 5.57] | same |
| Typing OR, excl. youtube-dl | 3.59 [2.19, 5.87] | same |
| **Dose-response** | 68.5→79.0→89.8→96.8% | `dose_response.json` |
| Trend test | chi2=211.5, p=6.5e-48; within-project z=6.06 | same |
| 2nd facet (raises) OR | 2.66 [2.07, 3.41], q=1.8e-15 | `care_signals.json` |
| Test code (nullable) OR | 0.28 [0.19, 0.41] — **sign flip** | same |
| **Risk-density ratio** | **3.79x [2.63, 5.75]**, P(>1)=1.0000 | `risk_density.json` |
| Effect where no CI checker | **2.09 [1.15, 3.80]** (51 projects) | `ci_enforcement.json` |
| Effect where checker in CI | 5.88 [2.78, 12.43] (64 projects) | same |
| Annotation \| docs fixed | 2.04 / 2.95 (both strata exclude 1) | `docstring_confound.json` |
| Documentation \| annot. fixed | 2.84 / **4.70** | same |
| Project concentration | 68.2% from 2 of 160 | `risk_summary*.json` |
| Hand-triaged sites | 180, 3 rounds, seeds published | `labeling/` |

## Reported negatives (kept, not buried)

- Caller consensus is a **weak specification-recovery** mechanism (R=0.229) and loses to
  an LLM baseline (F1 0.338 vs 0.791, BH q=1.6e-3).
- The trust-weighting layer contributes **nothing** (0.674 vs 0.682 unweighted, q=1.0).
- Our earlier "documentation is silent" motivation was **our parser's weakness**: an LLM
  reads R=0.708 from the same docstrings our regex parser reads R=0.146 from.
- The pilot's "test membership points the wrong way" (−17pp) **did not replicate** pooled
  (+4pp, overlapping CIs) — though it does reappear, strongly, once stratified.
- Within-*file* control is infeasible: only 8 of 434 multi-site files contain both an
  annotated and an unannotated enclosing function. Annotation is adopted file-wise.

## Desk-reject checklist

- [x] Maintenance/evolution framing, not AI/ML
- [x] `\documentclass[10pt,conference]{IEEEtran}`
- [x] Author block anonymised; grep for identifying strings returns none
- [x] GitHub URL → anonymous archive DOI placeholder
- [x] Acknowledgment removed
- [x] Data Availability after Conclusions
- [ ] Expand 4 → 10 pages
- [ ] Do NOT post arXiv preprint before the SANER decision

## Deadlines

| Date | Item |
|---|---|
| **Mon 21 Sep 2026** | **Abstract registration — MANDATORY, TOMORROW** |
| Fri 25 Sep 2026 | Full paper |
| Tue 1 Dec 2026 | Notification |
