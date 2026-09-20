/**
 * Chorus presentation — 10 slides, light mode.
 *
 * Palette intentionally anchored to the four-voice colors used in the matplotlib
 * figures so embedded charts feel native:
 *   intent  = 1F77B4 (blue)
 *   defacto = D62728 (red)
 *   docs    = 2CA02C (green)
 *   runtime = 9467BD (purple)
 *   accent  = FF7F0E (orange — the Chorus signature)
 */
const path = require("path");
const pptxgen = require("pptxgenjs");

const pres = new pptxgen();
pres.layout = "LAYOUT_16x9"; // 10" x 5.625"
pres.author = "Ojas";
pres.title = "Chorus: Mining Emergent Specifications from Caller Consensus";

// ---------- palette + type ----------
const C = {
  bg: "FFFFFF",
  ink: "1A3552",        // deep navy — headers
  body: "2C3E50",       // charcoal — body text
  muted: "8896A6",      // muted dividers / captions
  card: "F6F7FA",       // very light gray for soft cards
  cardBorder: "E5E9F0",
  intent: "1F77B4",
  defacto: "D62728",
  docs: "2CA02C",
  runtime: "9467BD",
  accent: "FF7F0E",
  green: "2A9D8F",
};
const FONT_TITLE = "Georgia";
const FONT_BODY = "Calibri";

const FIG = {
  voiceSupport: path.resolve(__dirname, "../reports/figures/figure_2_voice_support.png"),
  driftBreakdown: path.resolve(__dirname, "../reports/figures/figure_4_drift_breakdown.png"),
  trustScatter: path.resolve(__dirname, "../reports/figures/figure_6_trust_scatter.png"),
};

// ---------- helpers ----------
function addPageNumber(slide, n, total) {
  slide.addText(`${n} / ${total}`, {
    x: 9.0, y: 5.30, w: 0.7, h: 0.25,
    fontSize: 9, fontFace: FONT_BODY, color: C.muted, align: "right",
    margin: 0,
  });
}

/** Four-color voice dots motif — small decorative row. */
function addVoiceDots(slide, x, y, options = {}) {
  const r = options.r || 0.10;
  const gap = options.gap || 0.20;
  const voices = [C.intent, C.defacto, C.docs, C.runtime];
  voices.forEach((color, i) => {
    slide.addShape(pres.shapes.OVAL, {
      x: x + i * gap, y, w: r, h: r,
      fill: { color }, line: { color: color, width: 0 },
    });
  });
}

/** Title block: title + (optional) eyebrow above. Returns the y-baseline below the title. */
function addTitleBlock(slide, title, eyebrow) {
  if (eyebrow) {
    slide.addText(eyebrow.toUpperCase(), {
      x: 0.5, y: 0.35, w: 9.0, h: 0.3,
      fontSize: 10, fontFace: FONT_BODY, color: C.accent,
      bold: true, charSpacing: 4, margin: 0,
    });
  }
  slide.addText(title, {
    x: 0.5, y: eyebrow ? 0.65 : 0.45, w: 9.0, h: 0.7,
    fontSize: 28, fontFace: FONT_TITLE, color: C.ink,
    bold: true, margin: 0,
  });
}

const TOTAL = 10;

// =====================================================================
// Slide 1 — Title
// =====================================================================
{
  const s = pres.addSlide();
  s.background = { color: C.bg };

  // Big "Chorus" name
  s.addText("Chorus", {
    x: 0.5, y: 1.55, w: 9.0, h: 1.2,
    fontSize: 72, fontFace: FONT_TITLE, color: C.ink, bold: true,
    align: "center", margin: 0,
  });

  // Subtitle
  s.addText("Mining Emergent Specifications from Caller Consensus", {
    x: 0.5, y: 2.85, w: 9.0, h: 0.5,
    fontSize: 22, fontFace: FONT_TITLE, color: C.body,
    align: "center", margin: 0,
  });

  // Italic tagline
  s.addText('"Specifications reconstructed from the wreckage of disagreement."', {
    x: 0.5, y: 3.45, w: 9.0, h: 0.4,
    fontSize: 14, fontFace: FONT_TITLE, color: C.muted,
    italic: true, align: "center", margin: 0,
  });

  // Voice-dots motif, centered under tagline.
  addVoiceDots(s, 4.5 - 0.15, 4.20, { r: 0.14, gap: 0.30 });

  // Bottom credit line
  s.addText("Track 1 — Specification Elicitation  •  The Secure Program Synthesis Hackathon, 2026", {
    x: 0.5, y: 4.95, w: 9.0, h: 0.3,
    fontSize: 11, fontFace: FONT_BODY, color: C.muted,
    align: "center", margin: 0,
  });
  s.addText("Ojas", {
    x: 0.5, y: 5.20, w: 9.0, h: 0.3,
    fontSize: 11, fontFace: FONT_BODY, color: C.body,
    align: "center", bold: true, margin: 0,
  });
}

// =====================================================================
// Slide 2 — The problem
// =====================================================================
{
  const s = pres.addSlide();
  s.background = { color: C.bg };
  addTitleBlock(s, "A function's spec isn't written by its author.", "The problem");

  // Two-column comparison.
  // LEFT: docstring quote (in monospace style)
  s.addShape(pres.shapes.RECTANGLE, {
    x: 0.5, y: 1.60, w: 4.4, h: 3.3,
    fill: { color: C.card }, line: { color: C.cardBorder, width: 1 },
  });
  s.addText("itertools.groupby.__doc__", {
    x: 0.7, y: 1.75, w: 4.0, h: 0.3,
    fontSize: 11, fontFace: "Consolas", color: C.muted,
    bold: true, margin: 0,
  });
  s.addText(
    '"make an iterator that returns consecutive keys and groups from the iterable\\n\\n  iterable\\n    Elements to divide into groups according to the key function.\\n  key\\n    A function for computing the group category for each element."',
    {
      x: 0.7, y: 2.10, w: 4.0, h: 2.5,
      fontSize: 11, fontFace: "Consolas", color: C.body,
      margin: 0, valign: "top",
    }
  );

  // RIGHT: what the ecosystem learns the hard way
  s.addShape(pres.shapes.RECTANGLE, {
    x: 5.1, y: 1.60, w: 4.4, h: 3.3,
    fill: { color: "FFF5EC" }, line: { color: C.accent, width: 1 },
  });
  s.addText("What every Python dev learns the hard way", {
    x: 5.3, y: 1.75, w: 4.0, h: 0.3,
    fontSize: 11, fontFace: FONT_BODY, color: C.accent,
    bold: true, margin: 0,
  });
  s.addText("Input MUST be sorted by the key function — otherwise groupby silently produces wrong groups. No exception. No warning.", {
    x: 5.3, y: 2.10, w: 4.0, h: 1.1,
    fontSize: 14, fontFace: FONT_BODY, color: C.body,
    bold: true, margin: 0, valign: "top",
  });
  s.addText("This constraint is documented", {
    x: 5.3, y: 3.30, w: 4.0, h: 0.3,
    fontSize: 13, fontFace: FONT_BODY, color: C.body, margin: 0,
  });
  s.addText("NOWHERE", {
    x: 5.3, y: 3.60, w: 4.0, h: 0.5,
    fontSize: 28, fontFace: FONT_TITLE, color: C.defacto,
    bold: true, margin: 0,
  });
  s.addText("in the function's docstring. It lives only in the ecosystem's collective memory.", {
    x: 5.3, y: 4.15, w: 4.0, h: 0.7,
    fontSize: 12, fontFace: FONT_BODY, color: C.body, italic: true, margin: 0,
  });

  addPageNumber(s, 2, TOTAL);
}

// =====================================================================
// Slide 3 — The reframe
// =====================================================================
{
  const s = pres.addSlide();
  s.background = { color: C.bg };
  addTitleBlock(s, "Specifications are emergent ecosystem beliefs.", "The reframe");

  // Big pull quote (italic, centered)
  s.addText(
    '"A function\'s specification isn\'t written by its author —\nit\'s written by everyone who calls it."',
    {
      x: 0.5, y: 1.60, w: 9.0, h: 1.1,
      fontSize: 24, fontFace: FONT_TITLE, color: C.ink,
      italic: true, align: "center", valign: "middle", margin: 0,
    }
  );

  // Three "what callers encode" cards
  const cards = [
    { title: "Pre-call guards", body: "assert / isinstance / if-not-None checks reveal expected input shape." },
    { title: "Return-value usage", body: "subscripting, iteration, attribute access reveal expected output shape." },
    { title: "Exception handling", body: "try/except around the call reveals expected failure modes." },
  ];
  const cardW = 2.9, cardH = 1.5, startX = 0.5, gap = 0.15;
  cards.forEach((c, i) => {
    const x = startX + i * (cardW + gap);
    s.addShape(pres.shapes.RECTANGLE, {
      x, y: 3.05, w: cardW, h: cardH,
      fill: { color: C.card }, line: { color: C.cardBorder, width: 1 },
    });
    s.addText(c.title, {
      x: x + 0.2, y: 3.20, w: cardW - 0.4, h: 0.35,
      fontSize: 13, fontFace: FONT_BODY, color: C.ink, bold: true, margin: 0,
    });
    s.addText(c.body, {
      x: x + 0.2, y: 3.60, w: cardW - 0.4, h: 0.85,
      fontSize: 11, fontFace: FONT_BODY, color: C.body, margin: 0, valign: "top",
    });
  });

  // Closing line
  s.addText("Independent callers ≈ weak noisy annotators of the same underlying contract.", {
    x: 0.5, y: 4.80, w: 9.0, h: 0.4,
    fontSize: 13, fontFace: FONT_TITLE, color: C.muted,
    italic: true, align: "center", margin: 0,
  });

  addPageNumber(s, 3, TOTAL);
}

// =====================================================================
// Slide 4 — The four voices
// =====================================================================
{
  const s = pres.addSlide();
  s.background = { color: C.bg };
  addTitleBlock(s, "Four voices, one contract.", "Framework");

  const voices = [
    { name: "Spec_intent", color: C.intent, who: "Typed • internal • test callers", tells: "What the design meant the function to do" },
    { name: "Spec_defacto", color: C.defacto, who: "External • popular • production callers", tells: "What the ecosystem actually relies on" },
    { name: "Spec_docs", color: C.docs, who: "Parsed docstring claims", tells: "What the documentation says" },
    { name: "Spec_runtime", color: C.runtime, who: "Hypothesis-driven probing", tells: "What the function actually does" },
  ];

  const colW = 2.16, startX = 0.5, gap = 0.13, y = 1.55, h = 3.05;
  voices.forEach((v, i) => {
    const x = startX + i * (colW + gap);
    // Card body
    s.addShape(pres.shapes.RECTANGLE, {
      x, y, w: colW, h,
      fill: { color: C.card }, line: { color: C.cardBorder, width: 1 },
    });
    // Voice color dot
    s.addShape(pres.shapes.OVAL, {
      x: x + 0.2, y: y + 0.2, w: 0.28, h: 0.28,
      fill: { color: v.color }, line: { color: v.color, width: 0 },
    });
    // Voice name (monospace-feel)
    s.addText(v.name, {
      x: x + 0.55, y: y + 0.18, w: colW - 0.7, h: 0.3,
      fontSize: 13, fontFace: "Consolas", color: C.ink, bold: true, margin: 0,
    });
    // Who section
    s.addText("VOICE OF", {
      x: x + 0.2, y: y + 0.65, w: colW - 0.4, h: 0.25,
      fontSize: 9, fontFace: FONT_BODY, color: v.color, charSpacing: 2, bold: true, margin: 0,
    });
    s.addText(v.who, {
      x: x + 0.2, y: y + 0.92, w: colW - 0.4, h: 0.7,
      fontSize: 11, fontFace: FONT_BODY, color: C.body, margin: 0, valign: "top",
    });
    // Tells section
    s.addText("TELLS YOU", {
      x: x + 0.2, y: y + 1.78, w: colW - 0.4, h: 0.25,
      fontSize: 9, fontFace: FONT_BODY, color: v.color, charSpacing: 2, bold: true, margin: 0,
    });
    s.addText(v.tells, {
      x: x + 0.2, y: y + 2.05, w: colW - 0.4, h: 0.85,
      fontSize: 11, fontFace: FONT_BODY, color: C.body, italic: true, margin: 0, valign: "top",
    });
  });

  // Below-strip callout
  s.addText("Disagreement BETWEEN voices is the signal — five finding categories follow.", {
    x: 0.5, y: 4.85, w: 9.0, h: 0.4,
    fontSize: 13, fontFace: FONT_TITLE, color: C.body, italic: true, align: "center", margin: 0,
  });
  addPageNumber(s, 4, TOTAL);
}

// =====================================================================
// Slide 5 — Architecture pipeline
// =====================================================================
{
  const s = pres.addSlide();
  s.background = { color: C.bg };
  addTitleBlock(s, "Five layers; the LLM only narrates.", "Architecture");

  const layers = [
    { tag: "L1",   name: "Call-site harvester",   sub: "AST traversal — deterministic",       color: C.ink },
    { tag: "L1.5", name: "Trust scoring",          sub: "w_intent and w_defacto per site",      color: C.ink },
    { tag: "L2",   name: "Aggregator",             sub: "weighted Wilson 95% CIs",              color: C.ink },
    { tag: "L3",   name: "Drift detector",         sub: "4 voices → 5 finding categories",      color: C.ink },
    { tag: "L4",   name: "LLM narrator",           sub: "NL summary + draft Lean spec",         color: C.accent },
  ];

  const boxW = 1.74, boxH = 1.5, startX = 0.45, gap = 0.10, y = 1.65;
  layers.forEach((l, i) => {
    const x = startX + i * (boxW + gap);
    const isLLM = l.tag === "L4";
    s.addShape(pres.shapes.RECTANGLE, {
      x, y, w: boxW, h: boxH,
      fill: { color: isLLM ? "FFF5EC" : C.card },
      line: { color: isLLM ? C.accent : C.cardBorder, width: isLLM ? 1.5 : 1 },
    });
    s.addText(l.tag, {
      x: x + 0.15, y: y + 0.15, w: boxW - 0.3, h: 0.35,
      fontSize: 14, fontFace: "Consolas", color: l.color, bold: true, margin: 0,
    });
    s.addText(l.name, {
      x: x + 0.15, y: y + 0.55, w: boxW - 0.3, h: 0.42,
      fontSize: 12, fontFace: FONT_BODY, color: C.ink, bold: true, margin: 0, valign: "top",
    });
    s.addText(l.sub, {
      x: x + 0.15, y: y + 1.00, w: boxW - 0.3, h: 0.45,
      fontSize: 9.5, fontFace: FONT_BODY, color: C.muted, margin: 0, valign: "top",
    });
    // Arrow between boxes
    if (i < layers.length - 1) {
      s.addShape(pres.shapes.LINE, {
        x: x + boxW + 0.005, y: y + boxH / 2,
        w: gap - 0.01, h: 0,
        line: { color: C.muted, width: 1.2, endArrowType: "triangle" },
      });
    }
  });

  // Bold callout below the pipeline
  s.addShape(pres.shapes.RECTANGLE, {
    x: 0.5, y: 3.55, w: 9.0, h: 0.95,
    fill: { color: "FFF5EC" }, line: { color: C.accent, width: 1 },
  });
  s.addText("Critical design invariant.", {
    x: 0.7, y: 3.65, w: 8.6, h: 0.3,
    fontSize: 12, fontFace: FONT_BODY, color: C.accent, bold: true, margin: 0,
  });
  s.addText("The LLM never invents a constraint. It only translates the constraints that L1–L3 have already proven into natural language and a draft Lean spec. An audit step drops any sentence referencing an unproven constraint ID.", {
    x: 0.7, y: 3.95, w: 8.6, h: 0.55,
    fontSize: 11, fontFace: FONT_BODY, color: C.body, margin: 0, valign: "top",
  });

  // Outputs row
  s.addText("→  Chorus Report:  per-constraint evidence with CIs  •  4-voice agreement table  •  classified drift findings  •  draft Lean 4 spec", {
    x: 0.5, y: 4.75, w: 9.0, h: 0.4,
    fontSize: 11, fontFace: FONT_BODY, color: C.body, italic: true, margin: 0,
  });

  addPageNumber(s, 5, TOTAL);
}

// =====================================================================
// Slide 6 — Trust weighting (the key methodological move)
// =====================================================================
{
  const s = pres.addSlide();
  s.background = { color: C.bg };
  addTitleBlock(s, "Two weights, not one.", "Trust weighting");

  // Left: the formula in a card
  s.addShape(pres.shapes.RECTANGLE, {
    x: 0.5, y: 1.55, w: 5.2, h: 3.4,
    fill: { color: C.card }, line: { color: C.cardBorder, width: 1 },
  });
  s.addText("Per call site (transparent linear combination):", {
    x: 0.7, y: 1.65, w: 4.9, h: 0.3,
    fontSize: 11, fontFace: FONT_BODY, color: C.muted, italic: true, margin: 0,
  });

  s.addText([
    { text: "w_intent", options: { fontFace: "Consolas", color: C.intent, bold: true } },
    { text: " = 1.0  + 0.5 · internal\n           + 0.3 · typed\n           + 0.4 · test\n           − 0.3 · in_try_block", options: { fontFace: "Consolas", color: C.body } },
  ], { x: 0.7, y: 2.05, w: 4.9, h: 1.2, fontSize: 12, margin: 0, valign: "top" });

  s.addText([
    { text: "w_defacto", options: { fontFace: "Consolas", color: C.defacto, bold: true } },
    { text: " = 1.0 + 0.5 · external\n           + 0.3 · popularity\n           + 0.2 · recency\n           − 0.4 · test", options: { fontFace: "Consolas", color: C.body } },
  ], { x: 0.7, y: 3.40, w: 4.9, h: 1.4, fontSize: 12, margin: 0, valign: "top" });

  // Right: why decompose
  s.addText("Why decompose?", {
    x: 6.0, y: 1.55, w: 3.5, h: 0.4,
    fontSize: 16, fontFace: FONT_TITLE, color: C.ink, bold: true, margin: 0,
  });
  s.addText([
    { text: "A single scalar 'trust' would collapse the exact distinction we want to preserve:", options: { bullet: false, breakLine: true } },
    { text: " ", options: { breakLine: true } },
    { text: "Tests inform ", options: { color: C.body } },
    { text: "intent", options: { color: C.intent, bold: true } },
    { text: " — but not actual production usage.", options: { color: C.body, breakLine: true } },
    { text: " ", options: { breakLine: true } },
    { text: "External callers inform ", options: { color: C.body } },
    { text: "defacto", options: { color: C.defacto, bold: true } },
    { text: " — but not the designer's mind.", options: { color: C.body, breakLine: true } },
    { text: " ", options: { breakLine: true } },
    { text: "Keeping the two voices separate is the whole point: disagreement between them is the latent-bug signal.", options: { italic: true, color: C.muted } },
  ], {
    x: 6.0, y: 2.0, w: 3.5, h: 3.0,
    fontSize: 12, fontFace: FONT_BODY, color: C.body, margin: 0, valign: "top", paraSpaceAfter: 2,
  });

  addPageNumber(s, 6, TOTAL);
}

// =====================================================================
// Slide 7 — Headline finding: groupby latent bug
// =====================================================================
{
  const s = pres.addSlide();
  s.background = { color: C.bg };
  addTitleBlock(s, "The latent bug Chorus surfaces.", "Headline result");

  // Embed Figure 2 on the left
  s.addImage({
    path: FIG.voiceSupport,
    x: 0.4, y: 1.55, w: 5.7, h: 2.8,
    altText: "Per-voice support bars for itertools.groupby with latent bug callout",
  });

  // Big stat on the right
  s.addText("intent voice", {
    x: 6.3, y: 1.55, w: 3.3, h: 0.3,
    fontSize: 11, fontFace: FONT_BODY, color: C.intent, bold: true, charSpacing: 2, margin: 0,
  });
  s.addText("56%", {
    x: 6.3, y: 1.80, w: 3.3, h: 0.6,
    fontSize: 36, fontFace: FONT_TITLE, color: C.intent, bold: true, margin: 0,
  });
  s.addText("support for arg0_sorted_before_call", {
    x: 6.3, y: 2.40, w: 3.3, h: 0.3,
    fontSize: 10, fontFace: FONT_BODY, color: C.body, margin: 0,
  });

  s.addText("defacto voice", {
    x: 6.3, y: 2.85, w: 3.3, h: 0.3,
    fontSize: 11, fontFace: FONT_BODY, color: C.defacto, bold: true, charSpacing: 2, margin: 0,
  });
  s.addText("40%", {
    x: 6.3, y: 3.10, w: 3.3, h: 0.6,
    fontSize: 36, fontFace: FONT_TITLE, color: C.defacto, bold: true, margin: 0,
  });
  s.addText("16-point gap → LATENT BUG", {
    x: 6.3, y: 3.70, w: 3.3, h: 0.3,
    fontSize: 10, fontFace: FONT_BODY, color: C.accent, bold: true, charSpacing: 1, margin: 0,
  });

  // Caption below the figure
  s.addText("Documented nowhere in itertools.groupby.__doc__. Reproducible in 6 seconds from a warm cache.", {
    x: 0.5, y: 4.55, w: 9.0, h: 0.4,
    fontSize: 11, fontFace: FONT_TITLE, color: C.muted, italic: true, align: "center", margin: 0,
  });

  // Annotated 30-site mini-tally
  s.addText("30 call sites • 16 files • 4 caller classes (test • internal • external • script)", {
    x: 0.5, y: 4.95, w: 9.0, h: 0.3,
    fontSize: 10, fontFace: FONT_BODY, color: C.body, align: "center", margin: 0,
  });

  addPageNumber(s, 7, TOTAL);
}

// =====================================================================
// Slide 8 — Drift findings & categories
// =====================================================================
{
  const s = pres.addSlide();
  s.background = { color: C.bg };
  addTitleBlock(s, "Every disagreement becomes a finding.", "Drift detection");

  // Left: Figure 3 (drift breakdown)
  s.addImage({
    path: FIG.driftBreakdown,
    x: 0.4, y: 1.55, w: 5.0, h: 2.5,
    altText: "Drift findings by category for the groupby case study",
  });

  // Right: 5-category legend cards
  const cats = [
    { name: "consensus_zone",  color: "888888", sev: "all four agree → adopt verbatim" },
    { name: "stale_docs",      color: "DEB887", sev: "intent+defacto+runtime, but docs silent" },
    { name: "caller_misuse",   color: "E6A23C", sev: "docs+runtime assert, defacto doesn't respect" },
    { name: "behavior_bug",    color: "C0392B", sev: "intent+defacto+docs assert, runtime fails" },
    { name: "latent_bug",      color: C.accent, sev: "intent ≠ defacto — ecosystem relies on undesigned behavior" },
  ];
  const rowH = 0.55, startY = 1.55, x = 5.7, w = 4.0;
  cats.forEach((c, i) => {
    const yy = startY + i * (rowH + 0.05);
    s.addShape(pres.shapes.RECTANGLE, {
      x: x - 0.05, y: yy, w: 0.07, h: rowH,
      fill: { color: c.color }, line: { color: c.color, width: 0 },
    });
    s.addText(c.name, {
      x: x + 0.1, y: yy + 0.02, w: w - 0.1, h: 0.25,
      fontSize: 11, fontFace: "Consolas", color: C.ink, bold: true, margin: 0,
    });
    s.addText(c.sev, {
      x: x + 0.1, y: yy + 0.25, w: w - 0.1, h: 0.3,
      fontSize: 9.5, fontFace: FONT_BODY, color: C.body, margin: 0, valign: "top",
    });
  });

  // Bottom strip
  s.addText("On groupby:  1 latent_bug  •  2 caller_misuse  •  1 stale_docs  •  0 behavior_bugs  •  0 consensus", {
    x: 0.5, y: 4.85, w: 9.0, h: 0.4,
    fontSize: 12, fontFace: FONT_TITLE, color: C.body, italic: true, align: "center", margin: 0,
  });

  addPageNumber(s, 8, TOTAL);
}

// =====================================================================
// Slide 9 — Capability comparison vs. prior work
// =====================================================================
{
  const s = pres.addSlide();
  s.background = { color: C.bg };
  addTitleBlock(s, "Where Chorus sits in the literature.", "Prior work comparison");

  // Build a comparison table.
  const grey = "8896A6";
  const headerFill = "EAEEF3";
  const head = (txt, opts = {}) => ({
    text: txt,
    options: { bold: true, fontFace: FONT_BODY, color: C.ink, fill: { color: headerFill }, align: "center", valign: "middle", fontSize: 10, ...opts },
  });
  const chorusHead = head("Chorus", {
    bold: true, color: C.accent, fill: { color: "FFF5EC" },
  });
  const Y = "✓", N = "✗";
  const cellBase = { fontFace: FONT_BODY, color: C.body, align: "center", valign: "middle", fontSize: 11 };
  const chorusCell = (txt) => ({ text: txt, options: { ...cellBase, color: txt === Y ? C.accent : grey, bold: txt === Y, fill: { color: "FFF8F0" } } });
  const cellY = { text: Y, options: { ...cellBase, color: C.green, bold: true } };
  const cellN = { text: N, options: { ...cellBase, color: grey } };
  const rowLabel = (txt) => ({ text: txt, options: { fontFace: FONT_BODY, color: C.ink, fontSize: 10.5, valign: "middle", align: "left", margin: 6 } });

  const data = [
    [head("Capability"), head("Docstring extr."), head("Daikon"), head("MAPO / usage mining"), head("LLM-direct"), chorusHead],
    [rowLabel("Works on legacy code without running it"),       cellY,                cellN,                cellY,           cellY,           chorusCell(Y)],
    [rowLabel("Mines spec from caller consensus"),               cellN,                cellN,                cellY,           cellN,           chorusCell(Y)],
    [rowLabel("Surfaces designer-vs-user drift"),                cellN,                cellN,                cellN,           cellN,           chorusCell(Y)],
    [rowLabel("Confidence intervals on each constraint"),        cellN,                cellY,                cellY,           cellN,           chorusCell(Y)],
    [rowLabel("Outputs draft formal spec (e.g. Lean)"),          cellN,                cellN,                cellN,           cellY,           chorusCell(Y)],
    [rowLabel("LLM not the source of constraints"),              cellY,                cellY,                cellY,           cellN,           chorusCell(Y)],
  ];

  s.addTable(data, {
    x: 0.4, y: 1.55, w: 9.2,
    colW: [3.6, 1.0, 0.9, 1.5, 1.1, 1.1],
    rowH: 0.42,
    border: { pt: 0.5, color: "D5DAE2" },
    fontSize: 11,
  });

  // Bottom call-out
  s.addText("Only Chorus surfaces designer-vs-user drift as a first-class finding.", {
    x: 0.5, y: 4.95, w: 9.0, h: 0.35,
    fontSize: 12, fontFace: FONT_TITLE, color: C.accent, italic: true, align: "center", bold: true, margin: 0,
  });

  addPageNumber(s, 9, TOTAL);
}

// =====================================================================
// Slide 10 — Takeaway / repo
// =====================================================================
{
  const s = pres.addSlide();
  s.background = { color: C.bg };

  // Main takeaway, two large lines
  s.addText("As LLMs author more code,", {
    x: 0.5, y: 1.20, w: 9.0, h: 0.7,
    fontSize: 30, fontFace: FONT_TITLE, color: C.ink, bold: true, align: "center", margin: 0,
  });
  s.addText([
    { text: "the distance between ", options: { color: C.body } },
    { text: "intent", options: { color: C.intent, bold: true } },
    { text: " and ", options: { color: C.body } },
    { text: "defacto", options: { color: C.defacto, bold: true } },
    { text: " widens.", options: { color: C.body } },
  ], {
    x: 0.5, y: 1.95, w: 9.0, h: 0.7,
    fontSize: 30, fontFace: FONT_TITLE, bold: true, align: "center", margin: 0,
  });

  // Italic AI-safety follow-up
  s.addText(
    "Every hallucinated caller-side assumption that 'works in practice' enters the defacto voice and never leaves.\nTools that pin down only the design's intent will fall behind the ecosystem they meant to govern.",
    {
      x: 0.5, y: 2.95, w: 9.0, h: 1.0,
      fontSize: 14, fontFace: FONT_TITLE, color: C.muted, italic: true, align: "center", margin: 0,
    }
  );

  // Voice-dot motif again
  addVoiceDots(s, 4.5 - 0.15, 4.15, { r: 0.13, gap: 0.30 });

  // GitHub + license footer block
  s.addShape(pres.shapes.LINE, {
    x: 2.5, y: 4.65, w: 5.0, h: 0,
    line: { color: C.cardBorder, width: 1 },
  });
  s.addText("github.com/<your-username>/chorus", {
    x: 0.5, y: 4.78, w: 9.0, h: 0.35,
    fontSize: 14, fontFace: "Consolas", color: C.ink, align: "center", bold: true, margin: 0,
  });
  s.addText("MIT licensed  •  27 unit tests  •  6-second reproducible groupby case study  •  Ojas, 2026", {
    x: 0.5, y: 5.15, w: 9.0, h: 0.3,
    fontSize: 10, fontFace: FONT_BODY, color: C.muted, align: "center", margin: 0,
  });
}

// ---------- write ----------
const out = path.resolve(__dirname, "../reports/Chorus_Presentation.pptx");
pres.writeFile({ fileName: out }).then((f) => {
  console.log("wrote", f);
});
