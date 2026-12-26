/* Panel renderers for the dashboard. Each render* takes a plain view object
   shaped like the contract in index.html's viewFromPayload() -- never the
   global payload -- so a later task can plug in live SQL results unchanged. */
(function (root) {
  "use strict";

  const { money, moneyTick, count, pct, quantile } = root.MD.format;
  const { tokens } = root.MD.charts;
  const { reliability, isReliable } = root.MD.guardrails;
  const T = () => tokens();

  /* ── choropleth support ─────────────────────────────────────────────────
     Geometry lives in us-states.js (us-atlas albers variant, pre-projected and
     pre-inset). Read it lazily, not at load time: panels.test.js loads this module
     with no window.US_STATES at all. */
  const GEOM = () => root.US_STATES || {};

  // The viewBox origin is NEGATIVE because the albers geometry starts at x = -58
  // (Alaska). A "0 0 975 610" box clips it; this cost a rebuild to find.
  const VIEWBOX = "-60 12 1085 595";
  const V = () => root.MD.svg;

  /* Mounts an svg.js chart into its host. dotPlot and dumbbellPlot cannot measure their own
     host -- svg.js is deliberately DOM-free -- so the width is read here. Without it a
     caller silently gets a 760-wide viewBox in a 526px box and 7.3px labels, which is
     the defect this helper exists to make unrepeatable.

     `renderer` names the svg.js function to call, so dumbbellPlot gets the same width
     injection rather than re-opening the footgun at its own call site. Charts that
     build bespoke SVG (hero 3's Lorenz curve, hero 5's scatter) take no spec object
     and read their host directly; generalising further for two callers that share no
     shape would be inventing a framework. */
  /* The text equivalent behind each plate's SHOW TABLE toggle.

     frame() marks every chart role="img", so a chart's marks are presentational
     and a screen reader gets one sentence for the whole figure. For a long time
     only hero 4 had a table, while a comment in svg.js claimed "the SHOW TABLE
     toggles" covered the rest. They did not exist. These are them.

     Each table follows its chart's filters: a table showing a different cohort
     than the chart beside it would be worse than no table at all. */
  function staticTable(id, cols, rows) {
    const host = document.getElementById(id);
    if (!host) { console.warn(`staticTable: no element #${id}`); return; }
    if (!rows.length) {
      host.innerHTML = '<tbody><tr><td class="l">No rows under this filter.</td></tr></tbody>';
      return;
    }
    host.innerHTML =
      `<thead><tr>${cols.map((c) =>
        `<th class="${c.left ? "l" : ""}" style="cursor:default">${esc(c.h)}</th>`
      ).join("")}</tr></thead>`
      + `<tbody>${rows.map((r) => `<tr>${cols.map((c) =>
          `<td class="${c.left ? "l" : ""}">${esc(c.get(r))}</td>`
        ).join("")}</tr>`).join("")}</tbody>`;
  }


  function mountSvg(id, title, spec, renderer) {
    const host = document.getElementById(id);
    if (!host) {
      // A typo'd id would otherwise be an empty box with nothing in the console.
      console.warn(`mountSvg: no element #${id}`);
      return;
    }
    const draw = V()[renderer || "dotPlot"];
    host.innerHTML = (title ? `<h3 class="figtitle">${V().esc(title)}</h3>` : "")
      + draw(Object.assign({ t: T(), width: host.clientWidth || 760 }, spec));
  }
  // Callout labels for areas too small to hold one sit in a right margin at this x.
  const GUTTER_X = 952;

  /* Bounding box and centre straight off the path's own numbers. Every command in
     this data is M or L with absolute x,y pairs, so the coordinate stream is simply
     every other number -- no path parser needed. */
  function pathBox(d) {
    const n = d.match(/-?\d+(?:\.\d+)?/g);
    if (!n) return null;
    let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
    for (let k = 0; k < n.length - 1; k += 2) {
      const x = +n[k], y = +n[k + 1];
      if (x < x0) x0 = x;
      if (x > x1) x1 = x;
      if (y < y0) y0 = y;
      if (y > y1) y1 = y;
    }
    return { cx: (x0 + x1) / 2, cy: (y0 + y1) / 2, w: x1 - x0, h: y1 - y0 };
  }

  const providers = (n) => `${count(n)} provider${n === 1 ? "" : "s"}`;
  // A difference between two percentages is in points, not percent.
  const points = (v, d) => (Number.isFinite(v)
    ? `${v > 0 ? "+" : ""}${(v * 100).toFixed(d ?? 1)}` : "—");

  const esc = (t) => String(t).replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;");

  /* ── HERO 1 ─────────────────────────────────────────────────────────────── */
  function geoByState(geoRows, filters) {
    const acc = {};
    for (const r of geoRows) {
      if (filters.ruca !== "all" && r.ruca !== filters.ruca) continue;
      const a = acc[r.state] || (acc[r.state] = { premium: 0, pymt: 0, benes: 0 });
      a.premium += r.premium || 0;
      a.pymt += r.pymt || 0;
      a.benes += r.benes || 0;
    }
    return Object.entries(acc).map(([state, a]) => ({
      state, ...a, perBene: a.benes > 0 ? a.premium / a.benes : null,
      // premium = paid - standardized, so paid - premium is the standardized base.
      // The rate is what compares states; the dollar premium grows with state size.
      rate: a.pymt - a.premium > 0 ? a.premium / (a.pymt - a.premium) : null,
    }));
  }


  /* Four magnitude bins, and SIGN CARRIED BY FILL TEXTURE rather than by hue: solid is
     above the geographically standardized amount, a 45-degree rule-hatch is below. The
     ramp step then means magnitude on BOTH sides of zero -- eight distinguishable
     states instead of four, which is the resolution the tile map had to spend on sign.

     Quantising is also a contrast fix, though not the one the plan described. The old
     continuous ramp had a dead band where a fill fails 4.5:1 against EITHER ink, and
     binning does make that band unreachable. What binning does NOT fix is the ink
     choice: r300 is a bin, and a single luminance threshold picks white on it at
     2.50:1. That is why the ink comes from rampInk() below and not from a threshold. */
  /* Label ink per ramp bin, taken from the arithmetic rather than from a luminance
     threshold. A single luminance-threshold picker CANNOT express this mapping:
     r300's relative luminance is 0.3694, just under a 0.4 cutoff, so it would choose
     white at 2.50:1 where --ink gives 7.11:1. Measured against each fill:

       bin 0  r100   --ink 13.45:1   white  1.32:1
       bin 1  r300   --ink  7.11:1   white  2.50:1
       bin 2  r500   --ink  3.30:1   white  5.39:1
       bin 3  r700   --ink  1.49:1   white 11.95:1

     The plan claimed quantising made that bad band unreachable. It does not --
     r300 IS one of the four bins, so the threshold was reachable on every load. */
  const rampInk = (bin) => (bin <= 1 ? T().ink1 : "#ffffff");

  const binOf = (v, bound) => Math.min(3, Math.floor(Math.abs(v) / bound * 4));

  function renderChoropleth(rows, filters, bound) {
    const host = document.getElementById("tilemap");
    const G = GEOM();
    if (!Object.keys(G).length) {
      // Loud, not silent: a blank panel would look like a filter with no matches.
      host.innerHTML = '<p class="empty">State geometry (js/us-states.js) did not load, '
        + 'so the map cannot be drawn. The ranking beside it is unaffected.</p>';
      return;
    }
    const ramp = T().ramp;
    const by = Object.fromEntries(rows.map(r => [r.state, r]));
    const per = (st) => (by[st] && by[st].perBene !== null ? by[st].perBene : null);

    // One pattern per bin. Pitch tightens as magnitude rises so the hatch reads as
    // ordered even in monochrome or in print.
    const defs = ramp.map((hex, i) => `<pattern id="h1rule${i}" width="${7 - i}" `
      + `height="${7 - i}" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">`
      + `<rect width="${7 - i}" height="${7 - i}" fill="${T().sheet}"/>`
      + `<line x1="0" y1="0" x2="0" y2="${7 - i}" stroke="${hex}" `
      + `stroke-width="${(1.4 + i * 0.5).toFixed(1)}"/></pattern>`).join("")
      + `<pattern id="h1nodata" width="5" height="5" patternUnits="userSpaceOnUse" `
      + `patternTransform="rotate(45)"><rect width="5" height="5" fill="${T().sheet}"/>`
      + `<line x1="0" y1="0" x2="0" y2="5" stroke="${T().hair}" stroke-width="1"/></pattern>`;

    // Label the eight largest by magnitude; the rest would collide.
    const ranked = Object.keys(G).filter(s => per(s) !== null)
      .sort((a, b) => Math.abs(per(b)) - Math.abs(per(a)));
    const labelled = new Set(ranked.slice(0, 8));

    const shapes = [], labels = [], callouts = [];
    for (const [st, d] of Object.entries(G)) {
      const v = per(st), box = pathBox(d);
      const sel = filters.state !== "all" && st === filters.state;
      const dim = filters.state !== "all" && !sel;
      // Selection rides on the OUTLINE, never on the fill: the fill is already
      // carrying both sign and magnitude.
      const edge = sel ? `stroke="${T().ink1}" stroke-width="2"`
        : `stroke="${T().muted}" stroke-width=".8"`;
      const fade = dim ? ' opacity=".35"' : "";

      if (v === null) {
        const tip = V().tipParts({ label: st, value: "No data for this filter" });
        shapes.push(`<path d="${d}" fill="url(#h1nodata)" ${edge}${fade}${tip}/>`);
        continue;
      }
      const b = binOf(v, bound), up = v >= 0;
      // Same three parts as every other mark, so one hover layer serves the map too.
      const t = V().tipParts({
        label: st,
        value: `${money(v, 2)} per beneficiary-proxy`,
        note: `${up ? "Above" : "Below"} the standardized amount`,
      });
      shapes.push(`<path d="${d}" fill="${up ? ramp[b] : `url(#h1rule${b})`}" ${edge}${fade}`
        + `${t}/>`);

      if (!labelled.has(st) || !box || dim) continue;
      if (box.w > 24 && box.h > 14) {
        // A hatched fill is mostly sheet, so it always takes the dark ink.
        const ink = up ? rampInk(b) : T().ink1;
        labels.push(`<text x="${box.cx.toFixed(0)}" y="${(box.cy + 3).toFixed(0)}" `
          + `text-anchor="middle" font-size="9.5" letter-spacing=".06em" `
          + `fill="${ink}">${esc(st)}</text>`);
      } else {
        callouts.push({ st, v, cx: box.cx, cy: box.cy });
      }
    }

    /* Too small to hold a label, so it goes in the right margin with a leader -- the
       atlas convention, and the only way DC/RI/DE/CT read at all. Stacked top-down and
       pushed apart so two leaders never land on the same line.
       ponytail: right gutter only. Every area small enough to need one is in the
       northeast; a western one would need a left gutter too. */
    callouts.sort((a, b) => a.cy - b.cy);
    let lastY = -Infinity;
    for (const c of callouts) {
      const ty = Math.max(c.cy, lastY + 14);
      lastY = ty;
      labels.push(`<polyline points="${(c.cx + 2).toFixed(0)},${c.cy.toFixed(0)} `
        + `${(GUTTER_X - 16)},${ty.toFixed(0)} ${(GUTTER_X - 4)},${ty.toFixed(0)}" `
        + `fill="none" stroke="${T().ink1}" stroke-width=".8"/>`
        + `<circle cx="${c.cx.toFixed(0)}" cy="${c.cy.toFixed(0)}" r="1.8" fill="${T().ink1}"/>`
        + `<text x="${GUTTER_X}" y="${(ty + 3).toFixed(0)}" font-size="9.5" `
        + `letter-spacing=".06em" fill="${T().ink1}">${esc(c.st)} ${esc(money(c.v, 2))}</text>`);
    }

    host.innerHTML = `<svg viewBox="${VIEWBOX}" role="img" aria-label="Geographic premium `
      + `per beneficiary-proxy by state. Solid fill is above the standardized amount, `
      + `ruled fill is below.">`
      /* The labels and callout leaders are drawn over the states, so without
         pointer-events="none" a label swallows the hover for the very state it
         names -- elementFromPoint returns the <text>, which is a sibling of the
         <path> and carries no tip, so closest() finds nothing and the map reads as
         having no data exactly where it is most legible. */
      + `<defs>${defs}</defs>${shapes.join("")}`
      + `<g pointer-events="none">${labels.join("")}</g></svg>`;
  }

  /* Eight keys plus a conditional ninth. The no-data key appears ONLY when a no-data
     area was actually drawn -- a legend key for a state the map does not contain is a
     claim about nothing, and this mockup grew phantom keys twice before this rule. */
  function hero1Legend(rows, bound) {
    const ramp = T().ramp;
    const G = GEOM();
    const drawnStates = rows.filter(r => G[r.state] && r.perBene !== null).length;
    const missing = Object.keys(G).length - drawnStates;
    const step = (i) => money(bound * (i + 1) / 4, 2);
    const solid = ramp.map((c, i) =>
      `<span class="lk"><i style="background:${c}"></i>${step(i)}</span>`).join("");
    const ruled = ramp.map((c, i) =>
      `<span class="lk"><i style="background:${T().sheet};background-image:`
      + `repeating-linear-gradient(45deg,transparent 0 ${6 - i}px,${c} ${6 - i}px `
      + `${(7.4 - i + i * 0.5).toFixed(1)}px)"></i>${step(i)}</span>`).join("");
    const nodata = missing > 0
      ? `<span class="lk"><i style="background:${T().sheet};background-image:`
        + `repeating-linear-gradient(45deg,transparent 0 3px,${T().hair} 3px 4px)"></i>`
        + `No data</span>`
      : "";
    return `<span class="lgroup">Solid · above standard</span>${solid}`
      + `<span class="lgroup">Ruled · below</span>${ruled}${nodata}`;
  }

  function renderHero1(view, filters) {
    const rows = geoByState(view.geo, filters);
    const G = GEOM();
    // Scale only over areas the map actually DRAWS. Territories like MP and FM are in
    // the data but have no geometry, and letting them set the bound compressed every
    // drawn state toward the midpoint.
    const drawn = rows.filter(r => G[r.state] && r.perBene !== null);
    const absSorted = drawn.map(r => Math.abs(r.perBene)).sort((a, b) => a - b);
    // p95 rather than max: Alaska's geographic adjustment is a genuine outlier at
    // roughly twice the next state, so anchoring on it flattens the other fifty. The
    // bin function clamps and the legend states the true range, so nothing is hidden.
    const bound = quantile(absSorted, 0.95) || 1;
    const lo = drawn.length ? Math.min(...drawn.map(r => r.perBene)) : Infinity;
    const hi = drawn.length ? Math.max(...drawn.map(r => r.perBene)) : -Infinity;

    renderChoropleth(rows, filters, bound);

    staticTable("tGeo", [
      { h: "State", left: true, get: (r) => r.state },
      { h: "Vs. standardized", get: (r) => (r.rate === null ? "—" : pct(r.rate)) },
      { h: "Per beneficiary-proxy", get: (r) => (r.perBene === null ? "—" : money(r.perBene, 2)) },
      { h: "Geographic premium", get: (r) => money(r.premium) },
      { h: "Medicare paid", get: (r) => money(r.pymt) },
    ], rows.slice().sort((a, b) => (b.rate || 0) - (a.rate || 0)));
    document.getElementById("ramp").innerHTML = hero1Legend(rows, bound);
    document.getElementById("rampScale").textContent = hero1Ramp(drawn, bound, lo, hi);

    // Extremes at both ends, by RATE. Mapped states only: a territory with a few
    // hundred thousand dollars of billing posts a rate no state can match (MP reads
    // -9.5% on $0.3M). A filter that selects nothing but territories still shows them.
    const sorted = (drawn.length ? drawn : rows).filter(r => r.rate !== null)
      .sort((a, b) => b.rate - a.rate);
    const pick = sorted.length > 20
      ? sorted.slice(0, 10).concat(sorted.slice(-10)) : sorted;

    mountSvg("cGeo", "Highest and lowest adjustment rates", {
      rows: pick,
      label: (r) => r.state,
      value: (r) => r.rate,
      fmt: (v) => pct(v, 0),
      fmtValue: (v) => pct(v),
      signed: true,
      axisTitle: "Medicare paid vs. the standardized amount",
      aria: "States with the highest and lowest geographic adjustment rates",
      tip: (r) => ({ label: r.state, value: `${pct(r.rate)} vs. standardized`,
                     note: `${money(r.premium)} on ${money(r.pymt)} paid` }),
    });

    document.getElementById("h1read").textContent = hero1Read(sorted);
  }

  /* Every readout below is a pure function of the view so it can be tested at
     cohort counts the national payload never produces. Static mode always hands
     these panels the full national arrays, so only live mode reaches the 1- and
     0-cohort branches — but the branches are chosen from the data, not from the
     mode, because "which mode am I in" is not something a renderer should know.

     The templates were written against the static payload, where nonpar_stats
     and the kpi block are national regardless of filter. Live mode recomputes
     them per filter, which is more correct and which drove the originals into
     sentences they were never written for: hero 1 naming one state as both
     extremes with a $0.00 spread between them. */
  const POLICY = "Geographic adjustment is deliberate Medicare policy (wages and "
    + "rent differ); its size is what is worth seeing.";

  function hero1Read(sorted) {
    if (!sorted.length) {
      return "No state matches this filter, so there is no geographic premium to read.";
    }
    if (sorted.length === 1) {
      // A spread needs two cohorts. Naming the same state as both extremes and
      // reporting $0.00 between them reads as a broken calculation.
      const one = sorted[0];
      return `Reading it: this filter selects a single cohort. ${one.state} providers were paid `
        + `${money(Math.abs(one.premium))} ${one.premium >= 0 ? "more" : "less"} than the `
        + `geographically standardized amount for the same services`
        // Math.abs on BOTH figures: "more"/"less" above already carries the
        // direction, so a signed per-beneficiary value reads as a double
        // negative ("$4.5K less … -$1.29 per beneficiary-proxy").
        + `${Number.isFinite(one.perBene)
            ? ` — ${money(Math.abs(one.perBene), 2)} per beneficiary-proxy` : ""}. `
        + `Comparing states needs more than one selected, so there is no spread to rank. `
        + POLICY;
    }
    const mx = sorted[0], mn = sorted[sorted.length - 1];
    const byDollars = sorted.slice().sort((a, b) => b.premium - a.premium);
    const most = byDollars[0], least = byDollars[byDollars.length - 1];
    const dir = (v, up, down) => (v >= 0 ? up : down);
    const abs = (v) => pct(Math.abs(v));
    const usd = (r) => `${r.state} (${money(Math.abs(r.premium))} `
      + `${dir(r.premium, "above", "below")})`;
    return `Reading it: on the same 50 high-volume services, Medicare paid ${mx.state} providers `
      + `${abs(mx.rate)} ${dir(mx.rate, "more", "less")} than the standardized amount and `
      + `${mn.state} providers ${abs(mn.rate)} ${dir(mn.rate, "more", "less")}. In dollars the `
      + `extremes are ${usd(most)} and ${usd(least)}, but those totals scale with how much care `
      + `a state delivers, so the rate is the fair comparison. ${POLICY}`;
  }

  function hero1Ramp(drawn, bound, lo, hi) {
    // lo/hi come from Math.min/max over `drawn`; at zero rows they are ±Infinity,
    // which money() renders as an em dash rather than "$Infinity".
    if (!drawn.length) return "no mapped state matches this filter";
    if (drawn.length === 1) {
      // Unlike h1read this chip has no "more"/"less" to carry the direction, so
      // it says it in the legend's own words rather than leaning on a minus sign
      // ("single cohort · -$8.95 per beneficiary-proxy" was the OK/Unknown case).
      return `single cohort · ${money(Math.abs(lo), 2)} `
        + `${lo < 0 ? "below" : "above"} standard per beneficiary-proxy`;
    }
    return `scale ±${money(bound, 2)} per beneficiary-proxy · actual range `
      + `${money(lo, 2)} to ${money(hi, 2)} (beyond the scale is clamped)`;
  }

  /* ── HERO 2 ─────────────────────────────────────────────────────────────── */
  function renderHero2(view, filters) {
    const st = view.nonparStats;
    const hi = filters.spec === "all" ? null : filters.spec;
    // Specialties with a real non-par cohort, PLUS whichever one the filter selected.
    // Warn, never hide: a thin specialty still shows, hollow and badged.
    const ok = view.nonpar.filter(d => d.measurable || d.specialty === hi)
      .sort((a, b) => b.gap - a.gap);
    const forced = !!hi && view.nonpar.some(d => d.specialty === hi && !d.measurable);

    /* Three things to say, three channels: sign is the position across the zero rule,
       reliability is filled (enough providers) or hollow (thin), and selection is the band
       behind the row plus the label going to ink. */
    const h2title = `Specialties with at least ${st.min_nonpar_providers} `
      + `providers with non-participating records`
      + (forced ? ` · plus ${hi}, hollow as a thin sample` : "");
    mountSvg("cNonPar", h2title, {
      rows: ok,
      label: (d) => d.specialty,
      value: (d) => d.gap,
      fmt: (v) => points(v, 0),
      fmtValue: (v) => points(v),
      signed: true,
      filled: (d) => isReliable(reliability(Number(d.n_n))),
      emphasis: (label) => label === hi,
      family: T().sans,
      highlight: (d) => !!hi && d.specialty === hi,
      axisTitle: "Difference in unpaid share (points)",
      aria: "Difference in the unpaid share of the allowed amount, by specialty",
      tip: (d) => ({
        label: d.specialty,
        value: `${pct(d.share_n)} unpaid vs. ${pct(d.share_y)}`,
        note: `non-participating vs. participating · ${count(d.cells)} matched services · `
          + `${providers(d.n_n)}`,
      }),
    });

    // How many providers stand behind each share. Log scale: the two groups differ by
    // three orders of magnitude.
    const cohort = view.nonpar.slice()
      .sort((a, b) => (b.n_n || 0) - (a.n_n || 0)).slice(0, 12);
    // The 4th argument selects the renderer; without it mountSvg would call dotPlot.
    mountSvg("cNonParAbs", "How many providers stand behind each share (log scale)", {
      rows: cohort,
      label: (d) => d.specialty,
      a: (d) => d.n_y,
      b: (d) => d.n_n,
      fmt: (v) => count(v),
      axisTitle: "Distinct providers",
      aria: "Participating and non-participating provider counts by specialty",
      tip: (d) => ({ label: d.specialty, value: `${count(d.n_y)} participating`,
                     note: `${count(d.n_n)} non-participating` }),
      legend: ["Providers with participating records", "With non-participating records"],
    }, "dumbbellPlot");

    staticTable("tNonPar", [
      { h: "Specialty", left: true, get: (d) => d.specialty },
      { h: "Unpaid, non-participating", get: (d) => pct(d.share_n) },
      { h: "Unpaid, participating", get: (d) => pct(d.share_y) },
      { h: "Difference (points)", get: (d) => points(d.gap) },
      { h: "Matched services", get: (d) => count(d.cells) },
      { h: "Allowed, non-participating", get: (d) => money(d.allowed) },
      { h: "Providers, participating records", get: (d) => count(d.n_y) },
      { h: "Providers, non-participating records", get: (d) => count(d.n_n) },
      // The threshold the chart encodes as filled-vs-hollow, said in words.
      { h: "Cohort", left: true, get: (d) => (d.measurable ? "At or above threshold" : "Thin") },
    ], ok);

    document.getElementById("h2read").textContent = hero2Read(view);
    document.getElementById("h2caveat").textContent = hero2Caveat(view);
  }

  // The allowed amount is what Medicare, the patient and any other insurer pay between them.
  const UNPAID = "The unpaid part is the deductible, the coinsurance and anything another "
    + "insurer owes. This file does not show who paid it.";

  function hero2Read(view) {
    const st = view.nonparStats;
    if (!st.specialties_compared) {
      return "No service in this filter has both kinds of record, so there is nothing "
        + "to compare here.";
    }
    if (st.specialties_compared === 1) {
      const d = view.nonpar[0];
      return `Reading it: in ${d.specialty}, ${pct(d.share_n)} of the allowed amount went unpaid `
        + `by Medicare on non-participating records, against ${pct(d.share_y)} at participating `
        + `rates for the same procedures and settings. That rests on ${providers(d.n_n)} with `
        + `non-participating records and ${count(d.cells)} matched `
        + `service${d.cells === 1 ? "" : "s"}. ${UNPAID}`;
    }
    const gap = Math.abs(st.share_n - st.share_y);
    return `Reading it: across ${st.specialties_compared} specialties and ${count(st.cells)} `
      + `matched services, Medicare left ${pct(st.share_n)} of the allowed amount unpaid on `
      + `non-participating records. At participating rates for the same services it would have `
      + `been ${pct(st.share_y)}, a difference of ${(gap * 100).toFixed(1)} points on `
      + `${money(st.allowed)} of allowed charges. ${UNPAID}`;
  }

  function hero2Caveat(view) {
    const st = view.nonparStats, floor = count(st.min_nonpar_providers);
    if (!st.specialties_compared) return "";
    if (st.specialties_compared === 1) {
      const d = view.nonpar[0];
      return d.measurable
        ? `Why it is not badged: ${providers(d.n_n)} with non-participating records is at or above `
          + `the ${floor} this page treats as enough for a stable share.`
        : `Why it is badged: ${providers(d.n_n)} with non-participating records is too few for a `
          + `stable share. One unusual biller can move it by several points, which is why ${floor} `
          + `is the floor. It is shown hollow and labelled rather than hidden.`;
    }
    return `Why the threshold: only ${st.measurable} of the ${st.specialties_compared} specialties `
      + `have ${floor} or more providers with non-participating records, and only those are charted. `
      + `In the others one unusual biller can move the share by several points.`;
  }

  /* ── HERO 3 ─────────────────────────────────────────────────────────────── */
  function renderHero3(view) {
    const pts = view.lorenz.map(p => ({ x: p.x, y: p.y }));
    /* A Lorenz curve IS a line, so it stays one. The only encoding decision is the
       reference diagonal: 1px dashed --ink-3, which is 4.72:1 where the old
       --ink-muted was 2.96:1 and failed. */
    (() => {
      /* This chart cannot use mountSvg, but the same rule holds: the viewBox must match the
         rendered width, or every label scales with the drawing. */
      const host = document.getElementById("cLorenz");
      const S = V(), t = T();
      const W = Math.max(320, host.clientWidth || 520), H = 360;
      const padL = 54, padR = 10, padT = 10, padB = 42;
      const x = S.scaleLinear([0, 1], [padL, W - padR]);
      const y = S.scaleLinear([0, 1], [H - padB, padT]);
      const curve = pts.map((p) => [x(p.x), y(p.y)]);
      let body = "";
      for (const tick of S.niceTicks(0, 1, 5)) {
        body += S.rule(padL, W - padR, y(tick), { stroke: t.grid });
      }
      body += S.pathLine([[x(0), y(0)], [x(1), y(1)]],
        { stroke: t.muted, width: 1, dash: "5 4" });
      body += S.pathLine(curve, { stroke: t.series, width: 2.2 });
      /* The curve is one <path>, so there is nothing per-datum to hover. These are
         invisible hit targets: no fill, no stroke, pointer-events="all" to stay
         hit-testable anyway. Subsampled to ~24 of the payload's 200 points -- at this
         width that is a target every ~22px, close enough to feel continuous without
         200 extra nodes in the DOM.

         Held back and appended LAST, after the axis and its labels. Drawn in place
         here they sat under the axis line, and the three targets nearest the origin
         -- where the curve is flattest and the "bottom 9% hold 0%" reading is the
         whole point of the chart -- were unhoverable. Hit targets go on top of
         everything, not just the mark they belong to. */
      const step = Math.max(1, Math.ceil(pts.length / 24));
      let hits = "";
      for (let i = 0; i < pts.length; i += step) {
        const p = pts[i];
        const tp = S.tipParts({
          label: `Bottom ${pct(p.x, 0)} of providers`,
          value: `${pct(p.y, 0)} of drug spend`,
        });
        hits += `<circle cx="${x(p.x).toFixed(2)}" cy="${y(p.y).toFixed(2)}" r="11" `
          + `fill="none" pointer-events="all"${tp}/>`;
      }
      body += S.axisBottom(x, H - padB, (v) => pct(v, 0),
        { axis: t.axis, muted: t.muted });
      for (const tick of S.niceTicks(0, 1, 5)) {
        body += `<text x="${padL - 8}" y="${y(tick) + 3.5}" text-anchor="end" `
          + `font-size="10.5" fill="${t.muted}">${pct(tick, 0)}</text>`;
      }
      body += `<text x="${padL}" y="${H - 6}" font-size="10.5" fill="${t.muted}">`
        + `Share of drug-billing providers, poorest to richest</text>`;
      body += hits;   // topmost, so nothing drawn above can swallow a hover
      host.innerHTML =
        `<h3 class="figtitle">Lorenz curve — Gini ${view.kpi.gini}</h3>`
        + `<div class="legend"><span class="lk">`
        + `<i style="background:${t.series}"></i>Actual distribution</span>`
        + `<span class="lk"><i style="background:${t.sheet};`
        + `border-color:${t.muted}"></i>Perfect equality</span></div>`
        + S.frame(W, H, body,
            { aria: `Lorenz curve of drug spend concentration, Gini ${view.kpi.gini}` });
    })();

    const j = view.jcodeTop.slice(0, 15);
    mountSvg("cJcode", "Largest drug codes by Medicare payment", {
      rows: j,
      label: (d) => d.hcpcs,
      value: (d) => d.pymt,
      fmt: moneyTick,
      fmtValue: (v) => money(v),
      axisTitle: "Medicare payment",
      aria: "Largest drug codes by Medicare payment",
      tip: (d) => ({ label: d.hcpcs, value: money(d.pymt),
                     note: `${count(d.providers)} providers` }),
    });

    /* The curve is 200 cumulative points; a dozen carry its meaning.

       The bottom-N rows are read off the plotted series, so the table cannot drift
       from the line above it. The top-N rows are NOT derived: the payload carries
       lorenz_top1/5/10, and deriving them lands on the nearest plotted x instead of
       the exact one -- 0.98995 rather than 0.99, which renders the headline figure
       as 49.0% against the 48.9% in the KPI ribbon two screens up. Two different
       numbers for one claim is exactly what a text equivalent must not introduce. */
    const atShare = (share) => {
      let best = pts[0];
      for (const q of pts) if (Math.abs(q.x - share) < Math.abs(best.x - share)) best = q;
      return best;
    };
    const k = view.kpi || {};
    const deciles = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]
      .map((d) => ({ label: `Bottom ${pct(d, 0)}`, y: atShare(d).y }))
      .concat([
        { label: "Top 10%", y: k.lorenz_top10 },
        { label: "Top 5%", y: k.lorenz_top5 },
        { label: "Top 1%", y: k.lorenz_top1 },
      ].filter((r) => r.y != null));

    staticTable("tLorenz", [
      { h: "Share of drug-billing providers", left: true, get: (r) => r.label },
      { h: "Share of drug spend", get: (r) => pct(r.y) },
    ], deciles);

    staticTable("tJcode", [
      { h: "HCPCS", left: true, get: (d) => d.hcpcs },
      { h: "Description", left: true, get: (d) => String(d.desc || "").slice(0, 58) },
      { h: "Medicare paid", get: (d) => money(d.pymt) },
      { h: "Providers", get: (d) => count(d.providers) },
    ], view.jcodeTop);

    document.getElementById("h3read").textContent = hero3Read(view);
  }

  function hero3Read(view) {
    const k = view.kpi;
    if (!k.n_drug_providers) {
      return "No provider in this filter billed a drug code, so there is no concentration "
        + "to measure.";
    }
    const bits = [];
    if (Number.isFinite(k.lorenz_top1))
      bits.push(`the top 1% of them account for ${pct(k.lorenz_top1)} of it`);
    if (Number.isFinite(k.lorenz_top10))
      bits.push(`the top 10% for ${pct(k.lorenz_top10)}`);
    // A cohort of one has no distribution, so the SQL returns no Gini for it.
    if (!Number.isFinite(k.gini)) {
      return `Reading it: ${count(k.n_drug_providers)} provider${k.n_drug_providers === 1
        ? "" : "s"} in this filter billed a drug code — too few for a concentration measure, `
        + `so no Gini is reported.`;
    }
    // "Extreme" is a claim about the number, and a narrower cohort can be far
    // more even than the nation as a whole. Let the number pick its own adjective.
    const verdict = k.gini >= 0.8 ? "extreme concentration"
      : k.gini >= 0.5 ? "substantial concentration"
        : "a relatively even distribution";
    return `Reading it: across ${count(k.n_drug_providers)} providers who billed at least one `
      + `drug code, ${bits.join(", and ")}${bits.length ? ". " : ""}A Gini of ${k.gini} is `
      + `${verdict} — for scale, US household income sits near 0.49. Much of this is `
      + `structural: infusion-heavy specialties buy and bill expensive biologics, so a few `
      + `practices carry enormous drug volume legitimately.`;
  }

  /* ── HERO 4 ─────────────────────────────────────────────────────────────── */
  const TIER_LABELS = { md: "Physician (MD/DO)", np: "Nurse Practitioner",
                        pa: "Physician Assistant", spec: "Specialist" };
  function renderHero4(view) {
    const tiers = view.credentialTiers.filter(t => TIER_LABELS[t]);
    const rows = view.credentials.filter(d => d.shared)
      .filter(d => tiers.some(t => d[t] !== null && d[t] !== undefined))
      .sort((a, b) => a.hcpcs.localeCompare(b.hcpcs));
    /* A HEATMAP, not a grouped bar chart. Four credential tiers are non-ordinal
       categories, and the largest mutually->=3:1 subset of a single blue ramp is two
       steps -- which is why index.html used to carry a comment admitting two of these
       four series failed 3:1. Drawing the matrix AS a matrix removes the problem
       instead of working around it: position carries the category, the ramp carries
       the value, and each cell prints its own number.

       Rendered as a real HTML grid rather than on a canvas, so the 24 values are
       selectable text, reachable by a screen reader through role="table", and printable.
       #cCred is therefore a <div>, not a <canvas>; it is no longer mounted as a chart.

       The plan also called for hatching thin cells, as the reference hatches n<200.
       Not implemented, because it is not measurable here: gold_hero_credentials_markup
       carries no per-cell provider count, only the ratio. Inventing a threshold would
       be a guardrail that asserts something nobody measured. */
    const cells = rows.flatMap(d => tiers.map(t => d[t]))
      .filter(v => v !== null && v !== undefined);
    const lo = Math.min(...cells), hi = Math.max(...cells);
    // Span the OBSERVED range, not zero to max: the values sit close together, so a
    // zero-based ramp would crush every cell into the top two bins.
    const span = hi - lo || 1;
    const ramp = T().ramp;
    const cellBin = (v) => Math.max(0, Math.min(3, Math.floor((v - lo) / span * 4)));

    const head = `<div class="hmrow hmhead" role="row">`
      + `<span role="columnheader">Code</span>`
      + tiers.map(t => `<span role="columnheader">${esc(TIER_LABELS[t])}</span>`).join("")
      + `</div>`;
    const body = rows.map(d => `<div class="hmrow" role="row">`
      + `<span class="hmcode" role="rowheader" aria-label="${esc(d.hcpcs)} · ${esc(d.desc)}"`
      + ` data-tip-label="${esc(d.hcpcs)}" data-tip-value="${esc(d.desc)}">${esc(d.hcpcs)}</span>`
      + tiers.map(t => {
          const v = d[t];
          if (v === null || v === undefined) {
            return `<span class="hmcell hmna" role="cell">&mdash;</span>`;
          }
          const bin = cellBin(v);
          /* The heatmap is HTML, not SVG, so it is the one chart tipParts() cannot
             build. It carries the same three attributes by hand instead, and
             aria-label replaces the title it used to have: in HTML the title
             ATTRIBUTE is the native tooltip, so keeping it would draw the grey
             system box underneath the styled one. aria-label announces the same
             thing and renders nothing -- and it is the better announcement anyway,
             since the cell's own text is only "2.06x". */
          const label = `${esc(d.hcpcs)} · ${esc(TIER_LABELS[t])} · `
            + `${v.toFixed(2)}x allowed`;
          return `<span class="hmcell" role="cell" style="background:${ramp[bin]};`
            + `color:${rampInk(bin)}" aria-label="${label}" `
            + `data-tip-label="${esc(d.hcpcs)}" `
            + `data-tip-value="${v.toFixed(2)}x allowed" `
            + `data-tip-note="${esc(TIER_LABELS[t])}">`
            + `${v.toFixed(2)}x</span>`;
        }).join("")
      + `</div>`).join("");

    document.getElementById("cCred").innerHTML = rows.length
      ? `<div class="hm" role="table" aria-label="Markup ratio by HCPCS code and `
        + `credential tier" style="--hmcols:${tiers.length}">${head}${body}</div>`
        + `<div class="legend"><span class="lgroup">Submitted &divide; allowed</span>`
        + ramp.map((c, i) => `<span class="lk"><i style="background:${c}"></i>`
            + `${(lo + span * (i + 1) / 4).toFixed(2)}x</span>`).join("")
        + `</div>`
      : `<p class="empty">No shared code has coverage in more than one credential tier `
        + `under this filter, so there is no matrix to draw.</p>`;

    const th = ["Code", "Description"].concat(tiers.map(t => TIER_LABELS[t]));
    document.getElementById("tCred").innerHTML =
      `<thead><tr>${th.map((h, i) =>
        `<th class="${i < 2 ? "l" : ""}" style="cursor:default">${h}</th>`).join("")}</tr></thead>`
      + `<tbody>${rows.map(d => `<tr><td class="l">${d.hcpcs}</td>`
        + `<td class="l">${d.desc.slice(0, 58)}</td>`
        + tiers.map(t => `<td>${d[t] === null || d[t] === undefined
          ? "—" : d[t].toFixed(2) + "x"}</td>`).join("") + `</tr>`).join("")}</tbody>`;

    // Rank tiers by their mean markup across the shared codes, rather than assuming
    // a direction. The ratio alone cannot say WHY a tier ranks high; the prose below
    // names the denominator because the charges themselves barely differ.
    const means = tiers.map(t => {
      const vals = rows.map(d => d[t]).filter(v => v !== null && v !== undefined);
      return { t, mean: vals.reduce((a, b) => a + b, 0) / (vals.length || 1), n: vals.length };
    }).filter(m => m.n).sort((a, b) => b.mean - a.mean);

    // Widest spread on a single code, whichever tiers form it.
    let widest = null;
    for (const d of rows) {
      const vals = tiers.map(t => ({ t, v: d[t] })).filter(x => x.v !== null && x.v !== undefined);
      if (vals.length < 2) continue;
      vals.sort((a, b) => b.v - a.v);
      const spread = vals[0].v - vals[vals.length - 1].v;
      if (!widest || spread > widest.spread)
        widest = { spread, d, hi: vals[0], lo: vals[vals.length - 1] };
    }

    document.getElementById("h4read").textContent = (means.length >= 2 && widest)
      ? `Reading it: averaged across these six codes, the highest multiple of the allowed amount `
        + `is ${TIER_LABELS[means[0].t]} (${means[0].mean.toFixed(2)}x) and the lowest is `
        + `${TIER_LABELS[means[means.length - 1].t]} `
        + `(${means[means.length - 1].mean.toFixed(2)}x), with `
        + `${TIER_LABELS[means.find(m => m.t === "md") ? "md" : means[1].t]} at `
        + `${(means.find(m => m.t === "md") || means[1]).mean.toFixed(2)}x. The widest single-code `
        + `spread is ${widest.d.hcpcs}: ${TIER_LABELS[widest.hi.t]} at `
        + `${widest.hi.v.toFixed(2)}x against ${TIER_LABELS[widest.lo.t]} at `
        + `${widest.lo.v.toFixed(2)}x. For nurse practitioners and PAs, a higher ratio mostly `
        + `reflects a lower denominator: Medicare's allowed amount for them is set below the `
        + `physician rate, while the charges they submit are about the same.`
      : "Not enough overlapping tier coverage on the shared codes to compare.";
  }

  /* ── HERO 5 ─────────────────────────────────────────────────────────────── */
  function renderHero5(view) {
    const rows = view.siteScatter.filter(d => d.f_pymt !== null && d.o_pymt !== null);
    const lim = Math.max(...rows.flatMap(d => [d.f_pymt, d.o_pymt])) * 1.05 || 1;
    const maxV = Math.max(...rows.map(d => d.f_svcs || 0)) || 1;
    const ss = view.siteStats;

    (() => {
      // Read the host's width rather than hardcoding it, same as cLorenz above.
      const host = document.getElementById("cSite");
      const S = V(), t = T();
      const W = Math.max(320, host.clientWidth || 520), H = 430;
      const padL = 62, padR = 12, padT = 10, padB = 44;
      const x = S.scaleLinear([0, lim], [padL, W - padR]);
      const y = S.scaleLinear([0, lim], [H - padB, padT]);
      let body = "";
      for (const tick of x.ticks(5)) {
        body += S.rule(padL, W - padR, y(tick), { stroke: t.grid });
      }
      body += S.pathLine([[x(0), y(0)], [x(lim), y(lim)]],
        { stroke: t.muted, width: 1, dash: "5 4" });
      for (const d of rows) {
        body += S.bubble(x(d.o_pymt), y(d.f_pymt),
          4 + 14 * Math.sqrt((d.f_svcs || 0) / maxV),
          { fill: t.series + "b0", stroke: t.series,
            tip: { label: d.hcpcs,
                   value: `facility ${money(d.f_pymt)} · office ${money(d.o_pymt)}`,
                   note: `${count(d.f_svcs)} facility services` } });
      }
      body += S.axisBottom(x, H - padB, moneyTick,
        { axis: t.axis, muted: t.muted });
      for (const tick of y.ticks(5)) {
        body += `<text x="${padL - 8}" y="${y(tick) + 3.5}" text-anchor="end" `
          + `font-size="10.5" fill="${t.muted}">${moneyTick(tick)}</text>`;
      }
      body += `<text x="${padL}" y="${H - 6}" font-size="10.5" fill="${t.muted}">`
        + `Office (non-facility) payment per service</text>`;
      host.innerHTML =
        `<h3 class="figtitle">The 60 highest-volume codes billed in both `
        + `settings</h3>`
        + S.frame(W, H, body,
            { aria: "Facility against office payment per service, bubble area is facility volume" });
    })();

    // Both directions on one signed axis -- showing only the positive tail is
    // how the original "savings" framing went wrong.
    /* The two slices are the largest and smallest savings of the SAME array, so a
       cohort with fewer than 16 codes puts one code in both. scaleBand's index-aware
       band draws it twice, same value, with contradictory tip notes -- "facility
       costs more" above "office costs more". De-dup by code; a live filter can
       easily return a short list. */
    const seenCode = new Set();
    const bar = view.siteBarNeg.slice(0, 8).concat(view.siteBarPos.slice(0, 8))
      .filter((d) => {
        if (seenCode.has(d.hcpcs)) return false;
        seenCode.add(d.hcpcs);
        return true;
      })
      .sort((a, b) => (b.savings || 0) - (a.savings || 0));
    mountSvg("cSiteBar", "Largest differentials, both directions", {
      rows: bar,
      label: (d) => d.hcpcs,
      value: (d) => d.savings,
      fmt: moneyTick,
      fmtValue: (v) => money(v),
      signed: true,
      axisTitle: "Facility premium (negative = office pays more)",
      aria: "Largest site-of-service differentials in both directions",
      tip: (d) => ({
        label: d.hcpcs,
        value: `${(d.savings || 0) >= 0 ? "facility costs more" : "office costs more"} `
          + `${money(Math.abs(d.savings || 0))}`,
        note: d.desc,
      }),
    });

    /* The full scatter, which is also the superset cSiteBar draws its 16 from. */
    staticTable("tSite", [
      { h: "HCPCS", left: true, get: (d) => d.hcpcs },
      { h: "Description", left: true, get: (d) => String(d.desc || "").slice(0, 48) },
      { h: "Facility", get: (d) => money(d.f_pymt) },
      { h: "Office", get: (d) => money(d.o_pymt) },
      { h: "Facility \u00f7 office", get: (d) => (d.ratio == null ? "\u2014" : d.ratio.toFixed(2) + "x") },
      { h: "Differential", get: (d) => money(d.savings) },
      { h: "Facility services", get: (d) => count(d.f_svcs) },
    ], rows.slice().sort((a, b) => (b.savings || 0) - (a.savings || 0)));


    document.getElementById("h5read").textContent =
      `Reading it: of ${count(ss.n_codes)} codes billed in both settings, `
      + `${count(ss.o_gt_f)} pay the physician MORE in an office and only `
      + `${count(ss.f_gt_o)} pay more in a facility — median facility rate is `
      + `${Number(ss.median_ratio).toFixed(2)}x the office rate. Netted out, facility billing is `
      + `${money(Math.abs(ss.net))} ${ss.net < 0 ? "cheaper" : "dearer"} on the professional `
      + `fee alone.`;
    document.getElementById("h5caveat").textContent =
      `Why this is not a savings estimate: this dataset holds only the physician's `
      + `professional fee. When a procedure moves into a facility, Medicare pays the hospital `
      + `separately under the Outpatient Prospective Payment System, which is a different `
      + `dataset entirely. So the ${money(Math.abs(ss.net))} is where payment MOVED, not money `
      + `saved — a genuine site-neutral estimate requires joining OPPS data. The `
      + `${money(ss.pos)} facility-premium tail is real, but it is outweighed by the `
      + `${money(Math.abs(ss.neg))} pointing the other way.`;
  }

  /* ── TREND ──────────────────────────────────────────────────────────────── */
  /* The three predictions in docs/HYPOTHESES.md, judged by the thresholds written there
     before the multi-year data was loaded. */
  function trendVerdicts(trend) {
    const first = trend[0], last = trend[trend.length - 1];
    const both = (r) => r.np_visit_share + r.pa_visit_share;
    const cover = trend.map((r) => r.coverage_pymt);
    const moved = Math.max(...cover) - Math.min(...cover);
    return [
      { claim: "Nurse practitioners and PAs see a larger share of office visits every year",
        held: trend.every((r, i) => !i || both(r) > both(trend[i - 1])),
        found: `${pct(both(first))} in ${first.year}, ${pct(both(last))} in ${last.year}` },
      { claim: "Drug payment is about as concentrated at the end as at the start",
        held: Math.abs(last.drug_gini - first.drug_gini) <= 0.02,
        found: `Gini ${first.drug_gini.toFixed(3)} in ${first.year}, `
          + `${last.drug_gini.toFixed(3)} in ${last.year}` },
      { claim: "This file covers a stable share of national Medicare payment",
        held: moved <= 0.03,
        found: `between ${pct(Math.min(...cover))} and ${pct(Math.max(...cover))}, a range of `
          + `${(moved * 100).toFixed(1)} points against a limit of 3` },
    ];
  }

  function trendRead(trend) {
    return "Reading it: three predictions were written down before this was run. "
      + trendVerdicts(trend).map((v) => `${v.claim}: ${v.held ? "held" : "wrong"}, ${v.found}.`)
        .join(" ");
  }

  function renderTrend(trend) {
    const years = trend.map((r) => r.year);
    const col = (k) => trend.map((r) => r[k]);
    const whole = (v) => pct(v, 0);
    const draw = (id, title, spec) => mountSvg(id, title,
      Object.assign({ years, height: 230 }, spec), "lineChart");
    draw("cTrendVisits", "Share of office visits", {
      max: 0.2, fmt: whole, fmtValue: pct,
      series: [{ label: "Nurse practitioners", values: col("np_visit_share") },
               { label: "PAs", values: col("pa_visit_share"), hollow: true }],
      aria: "Share of office visits by nurse practitioners and physician assistants, by year",
    });
    draw("cTrendGini", "Drug-payment Gini", {
      max: 1, fmt: (v) => v.toFixed(1), fmtValue: (v) => v.toFixed(3),
      series: [{ label: "Gini", values: col("drug_gini") }],
      aria: "Gini coefficient of drug payments across billing providers, by year",
    });
    draw("cTrendCover", "Share of national payment in this file", {
      max: 1, fmt: whole, fmtValue: pct,
      series: [{ label: "All services", values: col("coverage_pymt") },
               { label: "Drug codes", values: col("coverage_drug_pymt"), hollow: true }],
      aria: "Share of national Medicare payment covered by this file, by year",
    });
    staticTable("tTrend", [
      { h: "Year", left: true, get: (r) => r.year },
      { h: "NP share of visits", get: (r) => pct(r.np_visit_share) },
      { h: "PA share of visits", get: (r) => pct(r.pa_visit_share) },
      { h: "Office visits", get: (r) => count(r.office_visits) },
      { h: "Drug Gini", get: (r) => r.drug_gini.toFixed(3) },
      { h: "Top 1% of drug payment", get: (r) => pct(r.drug_top1_share) },
      { h: "National payment covered", get: (r) => pct(r.coverage_pymt) },
      { h: "Drug payment covered", get: (r) => pct(r.coverage_drug_pymt) },
      { h: "Medicare paid", get: (r) => money(r.total_pymt) },
      { h: "Records", get: (r) => count(r.n_records) },
    ], trend);
    document.getElementById("trendRead").textContent = trendRead(trend);
  }

  /* ── detail table ───────────────────────────────────────────────────────── */
  const PROV_COLS = [
    { k: "npi", t: "NPI", l: true },
    { k: "specialty", t: "Specialty", l: true },
    { k: "state", t: "State", l: true },
    { k: "drug_pymt", t: "Drug payment", f: money },
    { k: "total_pymt", t: "Total payment", f: money },
    { k: "share", t: "Drug share", f: v => pct(v, 1) },
  ];
  function provRows(view, filters, state) {
    return view.providers.filter(r =>
      (filters.state === "all" || r.state === filters.state) &&
      (filters.spec === "all" || r.specialty === filters.spec)
    ).sort((a, b) => {
      const x = a[state.sort], y = b[state.sort];
      if (typeof x === "string") return x.localeCompare(y) * state.dir;
      return ((x ?? -Infinity) - (y ?? -Infinity)) * state.dir;
    });
  }
  function renderProviders(view, filters, state) {
    const rows = provRows(view, filters, state);
    const pages = Math.max(1, Math.ceil(rows.length / state.size));
    state.page = Math.min(state.page, pages - 1);
    const slice = rows.slice(state.page * state.size, (state.page + 1) * state.size);

    document.getElementById("tProv").innerHTML =
      `<thead><tr>${PROV_COLS.map(c =>
        `<th class="${c.l ? "l" : ""}" data-k="${c.k}">${c.t}`
        + `${state.sort === c.k ? (state.dir < 0 ? " ▼" : " ▲") : ""}</th>`).join("")}</tr></thead>`
      + (slice.length
        ? `<tbody>${slice.map(r => `<tr>${PROV_COLS.map(c =>
            `<td class="${c.l ? "l" : ""}">${c.f ? c.f(r[c.k]) : r[c.k] || "—"}</td>`
          ).join("")}</tr>`).join("")}</tbody>`
        : `<tbody><tr><td colspan="${PROV_COLS.length}" class="empty">`
          + `No providers match this filter.</td></tr></tbody>`);

    document.querySelectorAll("#tProv th").forEach(th => th.onclick = () => {
      const k = th.dataset.k;
      if (state.sort === k) state.dir *= -1;
      // Live mode can return an empty cohort (a state x specialty nobody bills a
      // drug in); the static payload's 200 rows never could.
      else { state.dir = typeof (view.providers[0] || {})[k] === "string" ? 1 : -1;
             state.sort = k; }
      state.page = 0; renderProviders(view, filters, state);
    });

    document.getElementById("provPager").innerHTML = rows.length
      ? `<span>${count(rows.length)} providers · page ${state.page + 1} of ${pages}</span>`
        + `<button id="pPrev" ${state.page === 0 ? "disabled" : ""}>Previous</button>`
        + `<button id="pNext" ${state.page >= pages - 1 ? "disabled" : ""}>Next</button>`
      : "";
    const prev = document.getElementById("pPrev"), next = document.getElementById("pNext");
    if (prev) prev.onclick = () => { state.page--; renderProviders(view, filters, state); };
    if (next) next.onclick = () => { state.page++; renderProviders(view, filters, state); };
  }

  /* ── KPI ribbon, header, footer ─────────────────────────────────────────── */
  function renderStatics(payload) {
    const k = payload.kpi, m = payload.meta;
    const tiles = [
      ["Medicare paid", money(k.total_mdcr_pymt), `${m.data_year} professional fees`],
      ["Providers", count(k.n_providers), "distinct billing NPIs"],
      ["Procedure codes", count(k.n_hcpcs), "distinct HCPCS"],
      ["Drug-spend Gini", (k.gini ?? "—").toString(),
        `top 1% bill ${pct(k.lorenz_top1)} of it`],
      ["Records", count(m.source_rows), "provider × procedure × setting"],
      ["Facility pays less", `${count(payload.site_stats.o_gt_f)} / `
        + `${count(payload.site_stats.n_codes)}`, "codes, on the professional fee"],
    ];
    document.getElementById("kpis").innerHTML = tiles.map(([l, v, n]) =>
      `<div class="kpi"><div class="label">${l}</div><div class="value">${v}</div>`
      + `<div class="note">${n}</div></div>`).join("");

    document.getElementById("prov").innerHTML =
      `${count(m.source_rows)} provider-service records · CMS ${m.data_year} · `
      + `<code>${m.cms_file}</code> · Gold layer rebuilt ${m.generated}`;
    document.getElementById("srcLink").href = m.cms_url;
    document.getElementById("foot").textContent =
      `Built by Zaid Shaikh. Pipeline: PySpark + Delta Lake (Bronze → Silver → Gold), `
      + `originally on Azure Databricks. Data rebuilt from the public CMS source on `
      + `${m.generated}.`;
  }

  root.MD = root.MD || {};
  root.MD.panels = {
    TIER_LABELS, binOf, pathBox, rampInk,
    renderKpis: renderStatics,   // alias: the ribbon and header render together
    renderHero1, renderHero2, renderHero3, renderHero4, renderHero5, renderTrend,
    renderProviders, renderStatics, geoByState, mountSvg,
    // Exported for docs/js/panels.test.js: these are the only DOM-free parts of
    // this module, and the 1- and 0-cohort prose is otherwise reachable only by a
    // human clicking through filters on a live page.
    readouts: { hero1Read, hero1Ramp, hero2Read, hero2Caveat, hero3Read,
                trendRead, trendVerdicts },
  };
})(window);
