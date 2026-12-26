// Run: node --test docs/js/*.test.js   (the directory form is broken on Node 24)
/* Tests for the "Reading it" readouts.

   These templates were written against the static payload, where nonpar_stats
   and the kpi block are national regardless of filter. Live mode recomputes them
   per filter -- more correct -- which drove them into sentences nobody had
   written: hero 1 naming one state as both extremes with a $0.00 spread between
   them, hero 2 explaining a phenomenon with zero instances across "1
   specialties", hero 3 claiming "extreme concentration" for any Gini at all.
   All three shipped to the public site, and two review passes missed them
   because both checked values and badges, never the prose under a narrow filter.

   Two jobs here:
   1. Check the national sentences say what docs/data.json says.
   2. Exercise the 1-cohort and 0-cohort branches, which only a human clicking
      through filters on a live page could otherwise reach.

   The readouts themselves are DOM-free, which is why they are exported. */
const { test } = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");

global.window = {};
for (const f of ["format.js", "guardrails.js", "charts.js", "panels.js"]) {
  eval(fs.readFileSync(path.join(__dirname, f), "utf8"));
}
const P = global.window.MD.panels;
const R = P.readouts;
const DATA = JSON.parse(
  fs.readFileSync(path.join(__dirname, "..", "data.json"), "utf8"));
const NO_FILTER = { state: "all", ruca: "all", spec: "all" };

// The same shape index.html's viewFromPayload() builds, for the keys these
// readouts touch.
const nationalView = () => ({
  geo: DATA.geo,
  nonpar: DATA.nonpar,
  nonparStats: DATA.nonpar_stats,
  kpi: DATA.kpi,
});

// What renderHero1 hands hero1Read: MAPPED states, sorted by adjustment rate. The
// territories are excluded by hand here because panels.js reads the geometry off a
// global this file deliberately does not load.
const TERRITORIES = new Set(["AA", "AE", "AP", "AS", "FM", "GU", "MP", "PR", "PW", "VI", "XX", "ZZ"]);
const nationalSorted = () => P.geoByState(DATA.geo, NO_FILTER)
  .filter((r) => !TERRITORIES.has(r.state))
  .sort((a, b) => b.rate - a.rate);

/* ── hero 1 ──────────────────────────────────────────────────────────────── */

test("hero 1 leads with the adjustment rate, because dollars only rank state size", () => {
  // The page used to headline "a spread of $245.7M attributable to location". That is
  // NY's total minus OH's total: it grows with how much care a state delivers.
  const s = R.hero1Read(nationalSorted());
  const rows = nationalSorted(), hi = rows[0], lo = rows[rows.length - 1];
  const pct = (v) => (Math.abs(v) * 100).toFixed(1) + "%";
  assert.ok(s.includes(`${hi.state} providers ${pct(hi.rate)} more than the standardized amount`));
  assert.ok(s.includes(`${lo.state} providers ${pct(lo.rate)} less`));
  assert.match(s, /extremes are [A-Z]{2} \(\$[\d.]+M above\) and [A-Z]{2} \(\$[\d.]+M below\)/);
  assert.match(s, /scale with how much care a state delivers/);
  assert.doesNotMatch(s, /spread/);
  assert.doesNotMatch(s, /-\$/);
});

test("the adjustment rate is paid over standardized, not paid over paid", () => {
  const [r] = P.geoByState([{ state: "X", ruca: "Urban", premium: 20, pymt: 120, benes: 1 }],
    NO_FILTER);
  assert.equal(r.rate, 0.2);   // 120 paid against 100 standardized
  const [z] = P.geoByState([{ state: "Z", ruca: "Urban", premium: 5, pymt: 5, benes: 1 }],
    NO_FILTER);
  assert.equal(z.rate, null, "a zero standardized amount has no rate");
});

test("hero 1 at a single cohort does not name one state as both extremes", () => {
  // State=AK + RUCA=Large rural on the live site produced: "AK bills $2.5M more …
  // while AK bills $2.5M less — a spread of $0.00", which reads as a broken
  // calculation.
  const s = R.hero1Read([{ state: "AK", premium: 2500000, perBene: 25.9 }]);
  assert.match(s, /single cohort/);
  assert.match(s, /AK providers were paid \$2\.5M more/);
  assert.match(s, /\$25\.90 per beneficiary-proxy/);
  assert.doesNotMatch(s, /\$0\.00/);
  assert.doesNotMatch(s, /while/);
  assert.doesNotMatch(s, /spread of/);
  assert.equal(s.match(/AK/g).length, 1, "the state is named more than once");
});

test("hero 1 at a single cohort reports the sign of a negative premium", () => {
  const s = R.hero1Read([{ state: "OH", premium: -39800000, perBene: -6.89 }]);
  assert.match(s, /OH providers were paid \$39\.8M less/);
  assert.doesNotMatch(s, /-\$39\.8M (more|less)/);
});

test("hero 1 at a single negative cohort carries the sign once, not twice", () => {
  // AA + Large rural on the real cubes: premium -$4,502.93, perBene -$1.29.
  // "$4.5K less … -$1.29 per beneficiary-proxy" is a double negative --
  // the word already carries the direction.
  const s = R.hero1Read([{ state: "AA", premium: -4502.93, perBene: -1.29 }]);
  assert.match(s, /AA providers were paid \$4\.5K less .* — \$1\.29 per beneficiary-proxy/);
  // No signed currency anywhere in the sentence.
  assert.doesNotMatch(s, /-\$/);
});

test("hero 1 at a single cohort omits a missing per-beneficiary figure", () => {
  const s = R.hero1Read([{ state: "MP", premium: 1000, perBene: null }]);
  assert.doesNotMatch(s, /per beneficiary-proxy/);
  assert.doesNotMatch(s, /—\s*\./);
});

test("hero 1 with no cohort says so instead of rendering an empty line", () => {
  assert.equal(R.hero1Read([]),
    "No state matches this filter, so there is no geographic premium to read.");
});

test("hero 1's ramp chip degrades at one and zero cohorts", () => {
  assert.equal(R.hero1Ramp([], 1, Infinity, -Infinity),
    "no mapped state matches this filter");
  assert.equal(R.hero1Ramp([{}], 25.9, 25.9, 25.9),
    "single cohort · $25.90 above standard per beneficiary-proxy");
  // The chip carries no "more"/"less", so at a negative cohort it names the
  // direction in the legend's own words instead of relying on a minus sign.
  assert.equal(R.hero1Ramp([{}], 8.95, -8.95, -8.95),
    "single cohort · $8.95 below standard per beneficiary-proxy");
  // The national form is unchanged.
  assert.equal(R.hero1Ramp([{}, {}], 10.65, -6.89, 24.07),
    "scale ±$10.65 per beneficiary-proxy · actual range -$6.89 to $24.07 "
    + "(beyond the scale is clamped)");
});

/* ── hero 2 ──────────────────────────────────────────────────────────────── */

const share = (v) => (v * 100).toFixed(1) + "%";

test("hero 2 reports the unpaid share on both sides and never says what patients pay", () => {
  const v = nationalView(), st = v.nonparStats, s = R.hero2Read(v), c = R.hero2Caveat(v);
  assert.ok(s.includes(`${share(st.share_n)} of the allowed amount unpaid`));
  assert.ok(s.includes(`been ${share(st.share_y)}`));
  assert.match(s, /does not show who paid it/);
  assert.ok(c.includes(`only ${st.measurable} of the ${st.specialties_compared} specialties`));
  for (const t of [s, c]) assert.doesNotMatch(t, /patients pay|exposure|NaN|undefined/);
});

const oneSpecialty = (over) => {
  const d = Object.assign({ specialty: "Orthopedic Surgery", share_n: 0.31, share_y: 0.27, gap: 0.04,
    cells: 9, allowed: 5e4, n_y: 20699, n_n: 11, measurable: false }, over);
  return { nonpar: [d], kpi: DATA.kpi, nonparStats: { specialties_compared: 1, cells: d.cells,
    measurable: Number(d.measurable), min_nonpar_providers: 30, allowed: d.allowed,
    share_n: d.share_n, share_y: d.share_y } };
};

test("hero 2 at one specialty describes that specialty, not a distribution of one", () => {
  const s = R.hero2Read(oneSpecialty());
  assert.doesNotMatch(s, /across 1 specialties/);
  assert.match(s, /in Orthopedic Surgery, 31\.0% .* against 27\.0%/);
  assert.match(s, /11 providers with non-participating records and 9 matched services/);
  assert.match(R.hero2Read(oneSpecialty({ n_n: 1, cells: 1 })), /1 provider with .* 1 matched service\./);
});

test("hero 2's caveat explains the badge a single specialty does or does not wear", () => {
  const thin = R.hero2Caveat(oneSpecialty());
  assert.match(thin, /Why it is badged: 11 providers/);
  assert.match(thin, /30 is the floor/);
  assert.match(thin, /shown hollow and labelled rather than hidden/);
  assert.match(R.hero2Caveat(oneSpecialty({ n_n: 56, measurable: true })), /Why it is not badged/);
});

test("hero 2 with nothing to compare says so and drops the caveat", () => {
  const v = { nonpar: [], kpi: DATA.kpi,
    nonparStats: { specialties_compared: 0, measurable: 0, min_nonpar_providers: 30 } };
  assert.match(R.hero2Read(v), /No service in this filter has both kinds of record/);
  assert.equal(R.hero2Caveat(v), "");
});

/* ── trend ───────────────────────────────────────────────────────────────── */

test("each trend prediction is judged by the threshold written down before the run", () => {
  const year = (y, np, gini, cover) => ({ year: y, np_visit_share: np, pa_visit_share: 0.08,
    drug_gini: gini, coverage_pymt: cover });
  const verdicts = (...rows) => R.trendVerdicts(rows).map((v) => v.held);
  assert.deepEqual(verdicts(year(2020, .10, .900, .80), year(2021, .11, .910, .82), year(2022, .12, .919, .81)),
    [true, true, true]);
  // A dip in the middle, a Gini that moved .021, and coverage that swung 4 points.
  assert.deepEqual(verdicts(year(2020, .10, .900, .80), year(2021, .09, .910, .84), year(2022, .12, .921, .81)),
    [false, false, false]);
});

test("the trend sentence says which predictions were wrong", () => {
  const s = R.trendRead(DATA.trend), v = R.trendVerdicts(DATA.trend);
  assert.equal((s.match(/: held,/g) || []).length, v.filter((x) => x.held).length);
  assert.equal((s.match(/: wrong,/g) || []).length, v.filter((x) => !x.held).length);
  assert.doesNotMatch(s, /NaN|undefined/);
});

/* ── hero 3 ──────────────────────────────────────────────────────────────── */

test("hero 3 national prose names billing providers, not prescribers", () => {
  const k = DATA.kpi;
  assert.equal(R.hero3Read(nationalView()),
    `Reading it: across ${k.n_drug_providers.toLocaleString("en-US")} providers who billed at least `
    + `one drug code, the top 1% of them account for ${share(k.lorenz_top1)} of it, and the top 10% `
    + `for ${share(k.lorenz_top10)}. A Gini of ${k.gini} is `
    + "extreme concentration — for scale, US household income sits near 0.49. Much of this "
    + "is structural: infusion-heavy specialties buy and bill expensive biologics, so a few "
    + "practices carry enormous drug volume legitimately.");
});

test("hero 3 with no drug billers says so instead of reporting em dashes", () => {
  const v = { kpi: { n_drug_providers: 0, gini: "—", lorenz_top1: null, lorenz_top10: null } };
  assert.equal(R.hero3Read(v),
    "No provider in this filter billed a drug code, so there is no concentration to measure.");
});

test("hero 3 with a cohort too small for a Gini does not print one", () => {
  const v = { kpi: { n_drug_providers: 1, gini: "—", lorenz_top1: null, lorenz_top10: null } };
  const s = R.hero3Read(v);
  assert.match(s, /1 provider in this filter billed a drug code/);
  assert.match(s, /no Gini is reported/);
  assert.doesNotMatch(s, /—x|Gini of —/);
  assert.doesNotMatch(s, /extreme concentration/);
});

test("hero 3 lets the Gini pick its own adjective", () => {
  const at = (gini) => R.hero3Read({ kpi: { n_drug_providers: 353, gini,
    lorenz_top1: 0.4, lorenz_top10: 0.8 } });
  assert.match(at(0.905), /is extreme concentration/);
  assert.match(at(0.62), /is substantial concentration/);
  // The national sentence would have called this "extreme concentration" too.
  assert.match(at(0.31), /is a relatively even distribution/);
  assert.doesNotMatch(at(0.31), /extreme/);
});

/* ── choropleth helpers ─────────────────────────────────────────────────────
   Both are pure, and both encode a correctness claim that is invisible on screen:
   pathBox decides where a label lands, and binOf decides which of four fills a state
   gets. A silent off-by-one in either is a map that looks fine and is wrong. */

test("pathBox reads a bounding box straight off the path's coordinate stream", () => {
  // Every command in us-states.js is M or L with absolute x,y pairs, so the numbers
  // alternate x,y and no path parser is needed. That assumption is what this pins.
  const box = P.pathBox("M10 20L30 60L50 40");
  assert.deepEqual(box, { cx: 30, cy: 40, w: 40, h: 40 });
});

test("pathBox handles the negative x the albers geometry actually starts at", () => {
  // Alaska begins near x = -58. A box that clamped at 0 would mis-place its label.
  const box = P.pathBox("M-58 500L-20 520");
  assert.equal(box.cx, -39);
  assert.ok(box.w > 0, "a negative-origin path must still have positive width");
});

test("pathBox returns null for a path with no coordinates", () => {
  assert.equal(P.pathBox(""), null);
});

test("binOf quantises magnitude into exactly four bins, sign-independent", () => {
  const bound = 10;
  // Bin edges at 25/50/75% of the bound.
  assert.equal(P.binOf(0, bound), 0);
  assert.equal(P.binOf(2.4, bound), 0);
  assert.equal(P.binOf(2.5, bound), 1);
  assert.equal(P.binOf(4.9, bound), 1);
  assert.equal(P.binOf(5.0, bound), 2);
  assert.equal(P.binOf(7.4, bound), 2);
  assert.equal(P.binOf(7.5, bound), 3);
  assert.equal(P.binOf(10, bound), 3);
  // Sign must not change the bin: it is carried by fill texture, not by the ramp.
  for (const v of [2.5, 5.0, 7.5, 9.9]) {
    assert.equal(P.binOf(-v, bound), P.binOf(v, bound),
      `binOf(${-v}) and binOf(${v}) must land in the same bin`);
  }
});

test("binOf clamps beyond the bound instead of indexing off the ramp", () => {
  // The bound is a p95, so roughly 5% of states exceed it by construction -- Alaska
  // at over twice the next state. An unclamped index would read ramp[4] === undefined
  // and paint those states with fill="undefined".
  const bound = 10;
  assert.equal(P.binOf(10.0001, bound), 3);
  assert.equal(P.binOf(1e9, bound), 3);
  assert.equal(P.binOf(-1e9, bound), 3);
});

test("rampInk gives every ramp bin a label ink that actually passes 4.5:1", () => {
  /* The bug this pins: inkOn()'s single 0.4 luminance threshold picks WHITE on r300,
     whose luminance is 0.3694, and white on r300 is 2.50:1. The plan asserted that
     quantising made that band unreachable -- it does not, because r300 is one of the
     four bins. Caught by computing the ratios rather than trusting the table.

     Rather than hardcode the expected inks, this recomputes the contrast and asserts
     rampInk picked the better of the two. That way it still holds if the ramp is
     retuned. */
  const RAMP = ["#cde2fb", "#6da7ec", "#256abf", "#0d366b"];
  const lum = (hex) => {
    const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
      .map((v) => (v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4)));
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  };
  const ratio = (a, b) => {
    const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
    return (hi + 0.05) / (lo + 0.05);
  };
  const INK = "#16181a", WHITE = "#ffffff";

  for (let bin = 0; bin < RAMP.length; bin++) {
    const fill = RAMP[bin];
    const picked = P.rampInk(bin) === WHITE ? WHITE : INK;
    const got = ratio(picked, fill);
    const best = Math.max(ratio(INK, fill), ratio(WHITE, fill));
    assert.ok(got >= 4.5,
      `bin ${bin} (${fill}) label ink is ${got.toFixed(2)}:1, below AA`);
    assert.ok(Math.abs(got - best) < 0.01,
      `bin ${bin} (${fill}) picked the worse ink: ${got.toFixed(2)}:1 when ${best.toFixed(2)}:1 was available`);
  }
});

test("rampInk degrades to the dark-fill ink past the end of the ramp", () => {
  /* binOf clamps to 0..3, but a future caller might not. Asserted as a CHOICE rather
     than as a truthy value: this harness has no document, so readTokens() never ran and
     T().ink1 is undefined -- which is exactly the dark branch. Checking truthiness here
     would test the harness, not the mapping. */
  assert.equal(P.rampInk(99), P.rampInk(3),
    "an out-of-range bin must behave like the darkest fill, not fall through to the dark ink");
  assert.notEqual(P.rampInk(0), P.rampInk(3),
    "bins 0 and 3 must not share an ink -- that would mean one of them fails contrast");
});

test("mountSvg dispatches to the named renderer", () => {
  // Task 7's cNonParAbs needs dumbbellPlot to get the same width injection as
  // dotPlot; a helper hard-wired to dotPlot would re-open the footgun it closes.
  const calls = [];
  const realSvg = global.window.MD.svg;
  global.window.MD.svg = Object.assign({}, realSvg, {
    dotPlot: (s) => { calls.push(["dotPlot", s.width]); return "<svg/>"; },
    dumbbellPlot: (s) => { calls.push(["dumbbellPlot", s.width]); return "<svg/>"; },
  });
  const hadDoc = Object.prototype.hasOwnProperty.call(global, "document");
  const realDoc = global.document;
  try {
    const host = { clientWidth: 480, innerHTML: "" };
    global.document = { getElementById: () => host };

    P.mountSvg("x", null, { rows: [] });
    P.mountSvg("y", null, { rows: [] }, "dumbbellPlot");

    assert.deepEqual(calls, [["dotPlot", 480], ["dumbbellPlot", 480]],
      "the 4th argument must select the renderer, and both must receive the host width");
  } finally {
    global.window.MD.svg = realSvg;
    if (hadDoc) global.document = realDoc; else delete global.document;
  }
});
