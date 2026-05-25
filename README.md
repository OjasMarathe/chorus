# Chorus

> Specifications reconstructed from the wreckage of disagreement.

**Chorus** mines emergent specifications from *caller consensus*. Rather than asking the author what a function does, it asks the ecosystem — every place the function is called encodes a tiny, silent assertion about what it's supposed to do. Stack a few dozen of those assertions and you have the *de facto* specification.

**Submission for [The Secure Program Synthesis Hackathon](https://apartresearch.com/sprints/secure-program-synthesis-hackathon-2026-05-22-to-2026-05-24), Track 1 (Specification Elicitation), 2026.**

---

## The thesis, in one sentence

*A function's specification isn't written by its author. It's written by everyone who calls it.*

Every call site is a weak, noisy annotation of program semantics: *"I'm passing you a non-empty string"*, *"I expect this not to raise"*, *"I'm subscripting your return so I expect it to be indexable."* Independent callers, taken as a population, are observers of the same underlying contract. Where they agree, you have high-confidence spec components. Where they disagree among themselves, you have an ambiguity to elevate to a human. Where they disagree with the function's documented or observed behavior, you have **specification drift** — a latent bug.

## The four-voice framework

Chorus computes four parallel views of a function's contract:

| Voice | Source | What it tells you |
|---|---|---|
| **Spec_intent** | Trust-weighted aggregate from typed / internal / tested callers | What the design *meant* the function to do |
| **Spec_defacto** | Trust-weighted aggregate from production / external / heavily-reused callers | What the ecosystem actually *relies on* |
| **Spec_docs** | Parsed docstring | What the documentation *claims* |
| **Spec_runtime** | Hypothesis-driven probing of the actual function | What the function *actually* does |

Pairwise diffs across these four sources classify every finding:

- `consensus_zone` (all four agree) — adopt verbatim
- `stale_docs` (intent + defacto + runtime agree; docs disagree) — docs need updating
- `caller_misuse` (docs + runtime agree; defacto disagrees) — callers in the wild are wrong
- `behavior_bug` (intent + defacto + docs agree; runtime disagrees) — the function is broken
- `latent_bug` (intent ≠ defacto) — the function is being relied on for behavior it was never designed to provide

The last category is the killer finding: the failure mode that breaks legacy systems when someone "harmlessly" refactors. The author preserves Spec_intent; the ecosystem depended on Spec_defacto; the test suite (written against intent) doesn't catch it. **Chorus catches it before the refactor lands.**

## Architecture

```
                target function
                       │
                       ▼
              ┌────────────────────┐
              │  L1  Call-site     │   purely symbolic AST walk:
              │  feature           │   guards, exception handling,
              │  extraction        │   return-value usage, types,
              └────────────────────┘   mutability cues
                       │
                       ▼
              ┌────────────────────┐
              │  L1.5  Caller      │   per-site (w_intent, w_defacto):
              │  trust scoring     │   typed? internal? popular?
              └────────────────────┘   recent? defensive?
                       │
                       ▼
              ┌────────────────────┐
              │  L2  Probabilistic │   weighted Wilson 95% CIs over
              │  aggregator        │   each candidate constraint c,
              └────────────────────┘   per voice
                       │
                       ▼
              ┌────────────────────┐
              │  L3  Drift         │   pairwise diffs across the four
              │  detector          │   voices → classified findings
              └────────────────────┘
                       │
                       ▼
              ┌────────────────────┐
              │  L4  LLM narrator  │   NL summary + draft Lean spec
              │  (narrowest role)  │   — never the source of any
              └────────────────────┘   constraint, only narrates
                       │
                       ▼
                 Chorus Report
```

**The LLM is never the source of a constraint.** All constraints are computed in Layers 1–3 by deterministic and probabilistic procedures. Layer 4 only translates them into human-readable form.

## Quickstart

```bash
git clone https://github.com/<your-username>/chorus
cd chorus
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env             # then drop in API keys for the narrator

# Run Chorus on the headline demo: itertools.groupby in a real codebase
python3 scripts/run_groupby_case_study.py

# Or on any function in any Python codebase:
chorus mine --target itertools.groupby --corpus /path/to/codebase
```

## Layout

| Path | Contents |
|---|---|
| `src/chorus/harvester.py` | L1 — AST call-site harvester |
| `src/chorus/features.py` | L1 — symbolic feature extractor |
| `src/chorus/trust.py` | L1.5 — caller trust scoring |
| `src/chorus/aggregator.py` | L2 — weighted Wilson aggregator |
| `src/chorus/runtime_probe.py` | L3 helper — Hypothesis-driven runtime spec |
| `src/chorus/drift.py` | L3 — drift detector |
| `src/chorus/narrator.py` | L4 — LLM narration (the only LLM module) |
| `src/chorus/llm.py` | Provider routing for the narrator |
| `corpus/` | Curated case-study corpora |
| `scripts/` | End-to-end reproduction scripts |
| `evals/` | Run artifacts |
| `reports/` | Generated reports + final submission docx |
| `tests/` | pytest suite |

## Where Chorus sits in the literature

Chorus is most directly compared to:

- **Daikon** (Ernst et al., 2001) — mines invariants from *runtime traces*. Chorus uses *static* call-site evidence; it works on legacy code that can't be run safely.
- **Atlas Computing's `formal-specification-ide`** — an *authoring* assistant. Chorus mines specs *passively* from existing code.
- **API misuse mining** (MAPO, GrouMiner, NCBI/Bing's work) — mines usage patterns to *flag bugs*. Chorus mines them to *recover the spec*. Closest neighbor; we're orthogonal.
- **LLM-direct spec extraction** — the obvious 2026 approach. Chorus uses the LLM only as a narrator over evidence already computed.

What none of those do: surface *intent-vs-defacto drift* as a first-class finding by partitioning callers into trust-weighted voices.

## Citation

```bibtex
@misc{chorus2026,
  title  = {Chorus: Mining Emergent Specifications from Caller Consensus},
  author = {Ojas},
  year   = {2026},
  note   = {Submission to The Secure Program Synthesis Hackathon, Track 1}
}
```

## License

MIT (see `LICENSE`).
