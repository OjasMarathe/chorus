# Chorus — publication guide

This folder is a self-contained, Overleaf-ready IEEE paper.

```
reports/paper/
  main.tex                     # the paper (IEEEtran conference format, 4 pages)
  main.pdf                     # compiled proof
  figures/architecture.pdf     # Fig 1 — pipeline (full-width)
  figures/fig_corpus_summary.pdf   # Fig 2 — 957 sites across 30 repos
  figures/fig_signal_separation.pdf # Fig 3 — the typing-axis headline
```

Figure *sources* (TikZ/PGFPlots) live in `reports/figures/*.tex` if you want to edit them.

---

## Before you submit — fill 2 placeholders in main.tex

1. `$\langle$your affiliation$\rangle$` in the `\author{}` block → your institution.
2. The repo URL in the "Reproducibility" section → confirm it's your public GitHub.

---

## Step 1 — Compile on Overleaf (2 min)

1. Go to overleaf.com → New Project → Upload Project.
2. Zip the **contents** of `reports/paper/` (so `main.tex` is at the top level, with the `figures/` folder beside it) and upload.
3. Set the compiler to **pdfLaTeX** (Menu → Compiler). Recompile.
4. It builds as-is — the figures are pre-compiled PDFs, so no TikZ needed at build time.

(You already have `main.pdf` locally, so this step is only needed to edit online.)

## Step 2 — Post to arXiv (preprint; instant, not peer review)

- arXiv is a **preprint server**, not a venue. Posting there does **not** stop you
  submitting the same paper to a conference.
- You need **one endorser** for category `cs.SE` (Software Engineering). An endorser is
  **NOT a co-author** — it's a 2-click vouch that you're a real researcher. Ask an advisor
  or a `cs.SE` arXiv author. (Since Jan 2026, an institutional email alone no longer
  auto-endorses — you need the personal endorsement.)
- Submit: primary category `cs.SE`, optional cross-list `cs.PL`; license **CC BY 4.0**.
- Result: a permanent, citable arXiv ID + link, timestamping your idea.

## Step 3 — Submit to a peer-reviewed venue (the "real" publication)

Primary target: **SANER 2027, ERA track** (Early Research Achievements) — a 4-page track
that fits this paper exactly. Deadline ~late September 2026; event March 2027.
Backup: **MSR 2027** (~Nov 2026 deadline), Data & Tool Showcase track.

**Double-anonymous caveat.** SE venues review blind. The PDF you submit to the conference
must have **no author names** (anonymize the `\author{}` block; cite your own prior work in
the third person). The arXiv version keeps your name — that's fine; most venues allow
preprints. Always check the specific track's CFP for the exact preprint + anonymity rule.

## Step 4 — Decision (~6–8 weeks)

- **Accepted** → present it; it appears in the IEEE proceedings. *This* is the publication.
- **Rejected** → use the reviews to revise, submit to the next venue. Nothing is wasted.

---

## If you later want a FULL paper (10–12 pages)

Going from this 4-page ERA paper to a full research-track paper is **additive** — same
`main.tex`, you add content:

- **Bigger corpus:** 30 → 100–200 repos; 6 → 15–20 target functions.
- **Deeper analysis:** per-repo breakdowns, significance tests, cross-signal correlation.
- **Downstream validation:** file GitHub issues/PRs for the unguarded `re.match` sites and
  report maintainer confirmations — turns "latent risk" into "confirmed bugs."
- **Fuller Related Work + Threats to Validity**; possibly a Daikon baseline comparison.

None of the current content is thrown away; you extend it. (Ask and I'll do the expansion.)
