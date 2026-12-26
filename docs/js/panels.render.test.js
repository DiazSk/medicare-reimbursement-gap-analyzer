// Run: node --test docs/js/*.test.js
/* Render tests for the two charts that build their own SVG inline: cLorenz (hero 3)
   and cSite (hero 5). They take no spec object, so nothing else in the suite executes
   them -- and a transposed axis here does not draw a broken chart, it draws a clean
   one asserting the OPPOSITE of the finding under it: bubbles reflected across the
   diagonal, a Lorenz curve bowing above equality, or y plotted against y (a perfect
   diagonal, the picture of Gini 0, under a headline about extreme concentration).

   Run through the real panels.js against the real docs/data.json, with only the DOM
   stubbed: getElementById hands back a recorder with a clientWidth, and
   getComputedStyle supplies the tokens. */
"use strict";

const { test } = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");

const hosts = {};
const host = (id) => hosts[id] || (hosts[id] = { id, clientWidth: 606, innerHTML: "", textContent: "" });
global.document = { getElementById: host, documentElement: {} };
const TOK = { "--series": "#2a78d6", "--ink-3": "#6b6d72", "--hair": "#c9c7c4", "--sheet": "#f5f4f6" };
global.getComputedStyle = () => ({ getPropertyValue: (k) => TOK[k] || "#000000" });
global.window = {};
for (const f of ["format.js", "guardrails.js", "charts.js", "svg.js", "panels.js"]) {
  eval(fs.readFileSync(path.join(__dirname, f), "utf8"));
}
global.window.MD.charts.readTokens();
const P = global.window.MD.panels;
const DATA = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "data.json"), "utf8"));
const view = {
  geo: DATA.geo, nonpar: DATA.nonpar, nonparStats: DATA.nonpar_stats, lorenz: DATA.lorenz,
  jcodeTop: DATA.jcode_top, credentials: DATA.credentials,
  credentialTiers: DATA.credential_tiers, siteScatter: DATA.site_scatter,
  siteBarPos: DATA.site_bar_pos, siteBarNeg: DATA.site_bar_neg, siteStats: DATA.site_stats,
  providers: DATA.providers, kpi: DATA.kpi,
};
P.renderHero3(view);
P.renderHero4(view);
P.renderHero5(view);
P.renderStatics(DATA);
P.renderTrend(DATA.trend);
P.renderHero2(view, { state: "all", ruca: "all", spec: "all" });
const lorenz = hosts.cLorenz.innerHTML;
const site = hosts.cSite.innerHTML;
const cred = hosts.cCred.innerHTML;

const num = (s, k) => Number(new RegExp(`\\b${k}="([^"]+)"`).exec(s)[1]);
const near = (a, b, msg) => assert.ok(Math.abs(a - b) <= 0.011, `${msg}: ${a} vs ${b}`);

// Geometry from the task brief; the host is 606px wide.
const W = 606;
const L = { H: 360, padL: 54, padR: 10, padT: 10, padB: 42 };
const lx = (v) => L.padL + v * (W - L.padR - L.padL);
const ly = (v) => (L.H - L.padB) - v * (L.H - L.padB - L.padT);
const S5 = { H: 430, padL: 62, padR: 12, padT: 10, padB: 44 };

const site5 = (() => {
  const rows = view.siteScatter.filter((d) => d.f_pymt !== null && d.o_pymt !== null);
  const lim = Math.max(...rows.flatMap((d) => [d.f_pymt, d.o_pymt])) * 1.05;
  return {
    rows,
    maxV: Math.max(...rows.map((d) => d.f_svcs || 0)),
    sx: (v) => S5.padL + (v / lim) * (W - S5.padR - S5.padL),
    sy: (v) => (S5.H - S5.padB) - (v / lim) * (S5.H - S5.padB - S5.padT),
  };
})();

function paths(html) {
  return [...html.matchAll(/<path d="([^"]+)"[^>]*>/g)].map((m) => ({
    tag: m[0],
    pts: m[1].match(/[ML]-?[\d.]+,-?[\d.]+/g).map((p) => p.slice(1).split(",").map(Number)),
  }));
}

test("cLorenz draws the real payload's curve, ascending, from the lower-left corner", () => {
  assert.match(lorenz, /viewBox="0 0 606 360"/);
  const [curve] = paths(lorenz).filter((p) => !p.tag.includes("stroke-dasharray"));
  assert.equal(curve.pts.length, DATA.lorenz.length);
  DATA.lorenz.forEach((p, i) => {
    near(curve.pts[i][0], lx(p.x), `point ${i} x`);
    near(curve.pts[i][1], ly(p.y), `point ${i} y`);
  });
  // Endpoints are the corners: (0,0) at the bottom-left, (1,1) at the top-right.
  near(curve.pts[0][1], ly(0), "curve starts on the baseline");
  near(curve.pts[curve.pts.length - 1][0], lx(1), "curve ends at the right edge");
  near(curve.pts[curve.pts.length - 1][1], ly(1), "curve ends at the top");
});

test("cLorenz stays at or below the equality diagonal, and well below it mid-curve", () => {
  const [curve] = paths(lorenz).filter((p) => !p.tag.includes("stroke-dasharray"));
  // SVG y grows downward, so "below the diagonal" is a LARGER y than the diagonal's.
  const diag = (px) => ly((px - lx(0)) / (lx(1) - lx(0)));
  for (const [px, py] of curve.pts) {
    assert.ok(py >= diag(px) - 0.011, `curve above the diagonal at x=${px}: ${py} < ${diag(px)}`);
  }
  // Gini 0.906: at the median the poorest half holds almost nothing. A curve plotted
  // against itself would sit ON the diagonal and pass the loop above.
  const mid = curve.pts.reduce((b, p) => Math.abs(p[0] - lx(0.5)) < Math.abs(b[0] - lx(0.5)) ? p : b);
  assert.ok(mid[1] - diag(mid[0]) > 100, `the curve is not bowed below the diagonal: ${mid[1] - diag(mid[0])}`);
});

test("cLorenz's reference diagonal is dashed, 1px, and corner to corner", () => {
  const dashed = paths(lorenz).filter((p) => p.tag.includes("stroke-dasharray"));
  assert.equal(dashed.length, 1);
  assert.match(dashed[0].tag, /stroke-width="1"/);
  assert.deepEqual(dashed[0].pts.map((p) => p.map(Math.round)),
                   [[lx(0), ly(0)], [lx(1), ly(1)]].map((p) => p.map(Math.round)));
});

test("cLorenz puts its x axis on the baseline, below the plot", () => {
  const m = /<text x="([\d.]+)" y="([\d.]+)" text-anchor="middle"[^>]*>0%</.exec(lorenz);
  assert.ok(m, "no x-axis 0% label");
  near(Number(m[2]), ly(0) + 14, "x tick labels sit 14px under the baseline");
});

test("cLorenz floors a collapsed host at 320px", () => {
  const h = host("cLorenz");
  h.clientWidth = 0;
  P.renderHero3(view);
  assert.match(h.innerHTML, /viewBox="0 0 520 360"/, "a 0-width host falls back to 520");
  h.clientWidth = 100;
  P.renderHero3(view);
  assert.match(h.innerHTML, /viewBox="0 0 320 360"/, "a narrow host floors at 320");
  h.clientWidth = 606;
  P.renderHero3(view);
});

test("cSite puts office payment on x and facility payment on y, sized by facility volume", () => {
  assert.match(site, /viewBox="0 0 606 430"/);
  const { rows, maxV, sx, sy } = site5;
  const circles = [...site.matchAll(/<circle [^>]*>/g)].map((m) => m[0]);
  assert.equal(circles.length, rows.length);
  assert.ok(rows.some((d) => Math.abs(d.f_pymt - d.o_pymt) > 1),
            "payload has no asymmetric row, so a transposed axis would be invisible");
  rows.forEach((d, i) => {
    near(num(circles[i], "cx"), sx(d.o_pymt), `${d.hcpcs} cx (office payment)`);
    near(num(circles[i], "cy"), sy(d.f_pymt), `${d.hcpcs} cy (facility payment)`);
    near(num(circles[i], "r"), 4 + 14 * Math.sqrt((d.f_svcs || 0) / maxV), `${d.hcpcs} radius`);
    assert.match(circles[i], /stroke="#2a78d6"/, `${d.hcpcs} lost its 1px border`);
  });
});

// The dollar labels in the left gutter, bottom to top. The data decides how many there are.
const siteTicks = [...site.matchAll(/<text x="54" [^>]*text-anchor="end"[^>]*>\$([\d,]+)</g)]
  .map((m) => Number(m[1].replace(",", "")));

test("cSite's grid rules are horizontal and its diagonal runs corner to corner", () => {
  const lines = [...site.matchAll(/<line [^>]*>/g)].map((m) => m[0]);
  assert.ok(lines.length >= 3);
  for (const l of lines) assert.equal(num(l, "y1"), num(l, "y2"), `non-horizontal rule: ${l}`);
  // A rule at x(tick) is still horizontal, so also pin WHERE: one per y tick, plus
  // the x axis on the baseline.
  const ys = [...new Set(lines.map((l) => num(l, "y1")))].sort((a, b) => b - a);
  assert.ok(siteTicks.length >= 3 && siteTicks[0] === 0, `too few gridlines: ${siteTicks}`);
  assert.equal(ys.length, siteTicks.length, `one rule per tick (${siteTicks}), got ${ys}`);
  siteTicks.forEach((v, i) => near(ys[i], site5.sy(v), `rule for $${v}`));
  const [diag] = paths(site);
  near(diag.pts[0][0], S5.padL, "diagonal starts at x = 0");
  near(diag.pts[0][1], S5.H - S5.padB, "diagonal starts at y = 0");
  near(diag.pts[1][0], W - S5.padR, "diagonal ends at x = lim");
  near(diag.pts[1][1], S5.padT, "diagonal ends at y = lim");
});

test("cSite's y tick labels are the y scale's own values", () => {
  // Dollar labels on the left gutter, in order, matching the x axis' dollars.
  const x = [...site.matchAll(/text-anchor="middle"[^>]*>([^<]+)</g)].map((m) => m[1]);
  assert.deepEqual(siteTicks.map((v) => `$${v}`), x);
  const step = siteTicks[1];
  siteTicks.forEach((v, i) => assert.equal(v, i * step, `uneven ticks: ${siteTicks}`));
});

test("neither inline chart leaks NaN, Infinity or undefined into the markup", () => {
  for (const [name, html] of [["cLorenz", lorenz], ["cSite", site]]) {
    for (const bad of ["NaN", "Infinity", "undefined"]) {
      assert.ok(!html.includes(bad), `${name} contains ${bad}`);
    }
  }
});

/* Hero 4 is the one chart built from HTML spans rather than SVG, so it never went
   through svg.js's tipParts() and kept hand-written title="" attributes -- the
   browser's own grey, delayed tooltip, visibly different from the styled box every
   other chart shows. */

test("the heatmap's cells carry structured tip parts, like every other chart", () => {
  const cells = [...cred.matchAll(/<span class="hmcell"[^>]*>/g)].map((m) => m[0]);
  assert.ok(cells.length >= 12, `expected a matrix of cells, found ${cells.length}`);
  for (const c of cells) {
    assert.match(c, /data-tip-label="[^"]+"/, `cell has no tip label: ${c}`);
    assert.match(c, /data-tip-value="[^"]+"/, `cell has no tip value: ${c}`);
    assert.match(c, /data-tip-note="[^"]+"/, `cell has no tip note (the tier): ${c}`);
  }
});

test("the heatmap emits no title attribute, so no native tooltip competes", () => {
  /* In SVG a <title> CHILD is the screen-reader fallback and shows nothing on its
     own. In HTML the title ATTRIBUTE *is* the native tooltip, so leaving it beside
     data-tip would render both at once -- the styled box and the grey one under it. */
  assert.equal(cred.match(/\stitle="/g), null,
    "a title attribute survives in the heatmap and will show a native tooltip");
});

test("the heatmap announces each cell's full meaning to a screen reader", () => {
  // Dropping title must not cost the announcement: a cell's text is just "2.06x",
  // which says nothing about which code or which credential tier it belongs to.
  const cells = [...cred.matchAll(/<span class="hmcell"[^>]*>/g)].map((m) => m[0]);
  for (const c of cells) {
    assert.match(c, /aria-label="[^"]+"/, `cell has no aria-label: ${c}`);
  }
  assert.match(cred, /<span class="hmcode"[^>]*aria-label="[^"]+"/,
    "the row header lost the procedure description it used to carry in title");
});

test("a heatmap cell's tip names its code, its ratio and its tier", () => {
  const m = /<span class="hmcell"[^>]*data-tip-label="([^"]+)"[^>]*data-tip-value="([^"]+)"[^>]*data-tip-note="([^"]+)"/.exec(cred)
    || /<span class="hmcell"[^>]*>/.exec(cred);
  assert.ok(m && m.length === 4, `tip parts are not in label/value/note order: ${m && m[0]}`);
  const [, label, value, note] = m;
  assert.match(label, /^\d{5}$/, `label should be the HCPCS code, got "${label}"`);
  assert.match(value, /^\d+\.\d{2}x allowed$/, `value should be the ratio, got "${value}"`);
  assert.ok(note.length > 2, `note should be the credential tier, got "${note}"`);
});

test("cSiteBar draws each HCPCS once, even when the two slices overlap", () => {
  /* siteBarPos and siteBarNeg are the largest and smallest savings of the SAME
     array. A cohort with fewer than 16 codes puts a code in both, and scaleBand's
     index-aware band then drew it twice: same value, same position in the ordering,
     with contradictory tip notes -- "facility costs more" above "office costs
     more". A live filter can easily return a list this short. */
  const few = [
    { hcpcs: "11111", savings: 900, desc: "a", f_pymt: 9, o_pymt: 1, f_svcs: 5, ratio: 9 },
    { hcpcs: "22222", savings: 400, desc: "b", f_pymt: 4, o_pymt: 1, f_svcs: 4, ratio: 4 },
    { hcpcs: "33333", savings: -700, desc: "c", f_pymt: 1, o_pymt: 8, f_svcs: 3, ratio: 0.2 },
  ];
  const bySav = (a, b) => b.savings - a.savings;
  const overlapping = Object.assign({}, view, {
    siteBarPos: few.slice().sort(bySav),
    siteBarNeg: few.slice().sort((a, b) => a.savings - b.savings),
  });

  P.renderHero5(overlapping);
  const html = hosts.cSiteBar.innerHTML;
  for (const code of ["11111", "22222", "33333"]) {
    const n = (html.match(new RegExp(`data-tip-label="${code}"`, "g")) || []).length;
    assert.equal(n, 1, `${code} was drawn ${n} times`);
  }
  // and the real payload is unaffected
  P.renderHero5(view);
  assert.ok(hosts.cSiteBar.innerHTML.includes("<svg"), "the real cohort still draws");
});

test("the Lorenz table's top-N rows agree with the KPI ribbon", () => {
  /* Deriving the top-1% share from the plotted series lands on the nearest x,
     0.98995 rather than 0.99, and can differ from the ribbon two screens up by a
     tenth of a point. A text equivalent that disagrees with the figure it stands in for
     is worse than none. The top-N rows come from the payload; only the bottom-N
     rows are read off the curve. */
  P.renderHero3(view);
  const cells = [...hosts.tLorenz.innerHTML.split("<tr>").slice(2)]
    .map((r) => [...r.matchAll(/<td[^>]*>([^<]*)</g)].map((m) => m[1]))
    .filter((c) => c.length >= 2);
  const row = (label) => (cells.find((c) => c[0] === label) || [])[1];

  for (const [label, key] of [["Top 1%", "lorenz_top1"],
                              ["Top 5%", "lorenz_top5"],
                              ["Top 10%", "lorenz_top10"]]) {
    assert.equal(row(label), (DATA.kpi[key] * 100).toFixed(1) + "%",
      `${label} must render the payload's ${key}, not a value re-derived from the curve`);
  }

  // The two sources meet in the middle: bottom 90% and top 10% are complements.
  const b90 = parseFloat(row("Bottom 90%")), t10 = parseFloat(row("Top 10%"));
  assert.ok(Math.abs(b90 + t10 - 100) < 0.15,
    `bottom 90% (${b90}) and top 10% (${t10}) should sum to 100`);
});


test("hero 4 blames the denominator, not what NPs and PAs ask for", () => {
  /* The page used to say "Medicare's allowed amount barely moves between tiers, so
     the gap is in what gets asked for". Measured, it is the reverse: charges sit
     within about 3% of physicians' and the allowed amount is about 17% lower. */
  const s = hosts.h4read.textContent;
  assert.doesNotMatch(s, /barely moves|asked for/);
  assert.match(s, /allowed amount/);
  assert.match(s, /lower denominator/);
});

test("the KPI ribbon does not count non-participating providers", () => {
  // The flag is per provider x procedure x setting, so no provider count exists.
  assert.doesNotMatch(hosts.kpis.innerHTML, /articipating/);
  assert.ok(hosts.kpis.innerHTML.includes(DATA.meta.source_rows.toLocaleString("en-US")));
  assert.doesNotMatch(hosts.prov.innerHTML, /claim rows/);
});

test("the trend panel plots every loaded year, and its table carries the same years", () => {
  const n = DATA.trend.length;
  for (const [id, lines] of [["cTrendVisits", 2], ["cTrendGini", 1], ["cTrendCover", 2]]) {
    const html = hosts[id].innerHTML;
    assert.equal((html.match(/<circle/g) || []).length, n * lines, `${id} dropped a point`);
    assert.doesNotMatch(html, /NaN|undefined|Infinity/, id);
  }
  assert.equal((hosts.tTrend.innerHTML.match(/<tr>/g) || []).length, n + 1);
});

test("hero 2 charts the specialties with enough providers, in points", () => {
  const dots = (hosts.cNonPar.innerHTML.match(/<circle/g) || []).length;
  assert.equal(dots, DATA.nonpar_stats.measurable);
  assert.doesNotMatch(hosts.cNonPar.innerHTML + hosts.tNonPar.innerHTML, /NaN|undefined/);
  assert.match(hosts.tNonPar.innerHTML, /Unpaid, non-participating/);
});
