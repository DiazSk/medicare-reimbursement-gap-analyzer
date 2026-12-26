#!/usr/bin/env python
"""Aggregate the local Gold tables into docs/data.json for the static dashboard.

The Gold marts are too big to embed raw -- gold_hero_jcode_concentration and
dim_provider are both ~1M rows -- so this is where the dashboard's data budget is
enforced: every table is either small enough to ship whole, or reduced to the
specific shape a chart needs (a downsampled curve, a top-N slice, a scalar).

Everything is for the latest loaded year except the trend, which has a row per year.
DATA_LOADER_STRICT=1 is set because the loader otherwise returns an empty DataFrame when a
load fails, and that would publish an empty dashboard.

Usage:  python pipeline/publish_dashboard.py
"""

import json
import math
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
os.environ["DATA_LOADER_STRICT"] = "1"
sys.path.insert(0, str(REPO / "dashboard"))

import pandas as pd  # noqa: E402

import page_facts  # noqa: E402
from utils import data_loader as dl  # noqa: E402

OUT = REPO / "docs" / "data.json"
CMS_URL = ("https://data.cms.gov/provider-summary-by-type-of-service/"
           "medicare-physician-other-practitioners/"
           "medicare-physician-other-practitioners-by-provider-and-service")
LORENZ_POINTS = 200
# Fewer providers than this on the non-participating side and a specialty's share is noise.
# guardrails.js holds the same number as RELIABLE.
MIN_NONPAR_PROVIDERS = 30
EM_TIERS = {"md": "Physician (MD/DO)", "np": "Nurse Practitioner", "pa": "Physician Assistant"}
INDEX = REPO / "docs" / "index.html"


def num(v):
    """Decimal/NumPy/NaN -> plain JSON number or None."""
    if v is None or (isinstance(v, float) and not math.isfinite(v)):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if not math.isfinite(f) else f


def rnd(v, places=2):
    f = num(v)
    return None if f is None else round(f, places)


def require(df: pd.DataFrame, name: str, *columns: str) -> pd.DataFrame:
    """Fail loudly on an empty or unexpectedly-shaped table."""
    if df is None or df.empty:
        raise SystemExit(
            f"FAIL: Gold table '{name}' is empty. Run pipeline/run_local.py first."
        )
    missing = [c for c in columns if c not in df.columns]
    if missing:
        raise SystemExit(
            f"FAIL: '{name}' missing columns {missing}. Present: {list(df.columns)}"
        )
    print(f"  {name:<32} {len(df):>9,} rows")
    return df


def gini_from_lorenz(x, y) -> float:
    """Gini = 1 - 2 * area under the Lorenz curve (trapezoidal, full resolution)."""
    area = 0.0
    for i in range(1, len(x)):
        area += (x[i] - x[i - 1]) * (y[i] + y[i - 1]) / 2.0
    return 1.0 - 2.0 * area


def downsample(df: pd.DataFrame, n: int) -> pd.DataFrame:
    """Even stride, always keeping the first and last row."""
    if len(df) <= n:
        return df
    idx = [round(i * (len(df) - 1) / (n - 1)) for i in range(n)]
    return df.iloc[sorted(set(idx))]


def em_averages(shared_codes) -> dict:
    """Average charge and allowed amount for the shared office-visit codes, by credential.

    Every tier is weighted by the physicians' own mix of code and setting, so a difference
    between tiers is price and not a different mix of visits.
    """
    import duckdb

    fact = dl.load_fact_arrow(["hcpcs_cd", "place_of_srvc", "provider_tier", "Tot_Srvcs",  # noqa: F841
                               "Tot_Sbmtd_Chrg", "Tot_Mdcr_Alowd_Amt"])
    rows = duckdb.execute("""
        WITH cell AS (
            SELECT hcpcs_cd, place_of_srvc, provider_tier, SUM(Tot_Srvcs)::DOUBLE AS n,
                   SUM(Tot_Sbmtd_Chrg)::DOUBLE / SUM(Tot_Srvcs)::DOUBLE AS charge,
                   SUM(Tot_Mdcr_Alowd_Amt)::DOUBLE / SUM(Tot_Srvcs)::DOUBLE AS allowed
            FROM fact WHERE list_contains($codes, hcpcs_cd) GROUP BY ALL
        ), mix AS (
            SELECT hcpcs_cd, place_of_srvc, n AS weight FROM cell WHERE provider_tier = $md
        )
        SELECT provider_tier, SUM(charge * weight) / SUM(weight), SUM(allowed * weight) / SUM(weight)
        FROM cell JOIN mix USING (hcpcs_cd, place_of_srvc) GROUP BY 1
    """, {"codes": list(shared_codes), "md": EM_TIERS["md"]}).fetchall()
    found = {tier: (charge, allowed) for tier, charge, allowed in rows}
    return {k: {"charge": round(found[t][0], 2), "allowed": round(found[t][1], 2)}
            for k, t in EM_TIERS.items()}


def inject_into_index(payload: str) -> None:
    """Inline the payload into docs/index.html between its sentinels.

    The dashboard ships as ONE self-contained file so it opens from disk, an email
    attachment, or GitHub Pages with no server and no fetch (a file:// fetch would
    be blocked by CORS). docs/data.json is kept alongside it as the canonical,
    reusable extract.
    """
    if not INDEX.exists():
        print(f"  (no {INDEX.name} to inject into)")
        return
    html = INDEX.read_text()
    start, end = "/*DATA_START*/", "/*DATA_END*/"
    i, j = html.find(start), html.find(end)
    if i == -1 or j == -1:
        raise SystemExit(f"FAIL: sentinels {start}/{end} not found in {INDEX.name}")
    INDEX.write_text(html[: i + len(start)] + payload + html[j:])
    print(f"Injected {len(payload) / 1024:.1f} KB into {INDEX.name} "
          f"({INDEX.stat().st_size / 1024:.1f} KB total)")


def write_releases(log: pd.DataFrame) -> None:
    """Record which CMS releases this build used, for `ingest.py --news` to compare against."""
    latest = log.sort_values("loaded_at").groupby(["dataset", "source_year"])["url"].last()
    held = {f"{name} {year}": url for (name, year), url in latest.items()}
    (REPO / "pipeline" / "releases.json").write_text(json.dumps(held, indent=2) + "\n")


def main() -> int:
    print("Loading Gold tables:")
    geo = require(dl.load_hero_geo_arbitrage(), "gold_hero_geo_arbitrage",
                  "state_abrvtn", "ruca_bucket", "total_geo_premium", "total_pymt")
    nonpar = require(dl.load_hero_non_par_premium(), "gold_hero_non_par_premium",
                     "specialty", "unpaid_share_nonpar", "unpaid_share_par")
    jcode = require(dl.load_hero_jcode_concentration(), "gold_hero_jcode_concentration",
                    "npi", "drug_mdcr_pymt", "cum_share_providers", "cum_share_drug")
    cred = require(dl.load_hero_credentials_markup(), "gold_hero_credentials_markup",
                   "hcpcs_cd", "is_shared_e_and_m")
    site = require(dl.load_hero_site_neutral(), "gold_hero_site_neutral",
                   "hcpcs_cd", "F_pymt", "O_pymt", "site_neutral_savings")
    dprov = require(dl.load_provider_year(), "provider_year",
                    "npi", "participation_status", "provider_tier", "total_mdcr_pymt")
    dhcpcs = require(dl.load_dim_hcpcs(), "dim_hcpcs",
                     "hcpcs_cd", "is_drug", "national_mdcr_pymt")
    dgeo = require(dl.load_dim_geography(), "dim_geography",
                   "state_abrvtn", "n_providers", "total_mdcr_pymt")
    trend = require(dl.load_trend_yearly(), "gold_trend_yearly",
                    "source_year", "np_visit_share", "drug_gini", "coverage_pymt")
    log = require(dl.load_ingestion_log(), "ops/ingestion_log", "dataset", "file")
    write_releases(log)
    year = dl.data_year()
    release = log[(log["dataset"] == "provider_service") & (log["source_year"] == year)] \
        .sort_values("loaded_at").iloc[-1]

    out: dict = {}

    # ── meta ────────────────────────────────────────────────────────────────
    out["meta"] = {
        "cms_file": release["file"],
        "cms_url": CMS_URL,
        "data_year": year,
        "generated": date.today().isoformat(),
        "source_rows": int(trend.set_index("source_year").loc[year, "n_records"]),
    }

    # ── Hero 1: geographic arbitrage (state x RUCA, ships whole) ────────────
    geo = geo.copy()
    geo["_prem"] = geo["total_geo_premium"].map(num)
    geo["_pymt"] = geo["total_pymt"].map(num)
    geo["_benes"] = geo.get("total_benes_proxy", pd.Series([None] * len(geo))).map(num)
    geo["_svcs"] = geo.get("total_services", pd.Series([None] * len(geo))).map(num)
    out["geo"] = [
        {
            "state": r["state_abrvtn"], "ruca": r["ruca_bucket"],
            "premium": rnd(r["_prem"]), "pymt": rnd(r["_pymt"]),
            "benes": rnd(r["_benes"], 0), "svcs": rnd(r["_svcs"], 0),
            "prem_per_bene": rnd(r.get("geo_premium_per_bene"), 4),
        }
        for _, r in geo.iterrows()
        if isinstance(r["state_abrvtn"], str) and len(r["state_abrvtn"]) == 2
    ]

    # ── Hero 2: unpaid share by participation (per specialty, ships whole) ──
    out["nonpar"] = sorted(({
        "specialty": r["specialty"],
        "share_n": rnd(r["unpaid_share_nonpar"], 5),
        "share_y": rnd(r["unpaid_share_par"], 5),
        "gap": rnd(num(r["unpaid_share_nonpar"]) - num(r["unpaid_share_par"]), 5),
        "cells": rnd(r["n_matched_cells"], 0),
        "allowed": rnd(r["matched_allowed"]),
        "n_y": rnd(r["n_providers_par"], 0),
        "n_n": rnd(r["n_providers_nonpar"], 0),
        "measurable": r["n_providers_nonpar"] >= MIN_NONPAR_PROVIDERS,
    } for _, r in nonpar.iterrows()), key=lambda d: d["gap"], reverse=True)
    matched = float(nonpar["matched_allowed"].map(num).sum())
    out["nonpar_stats"] = {
        "specialties_compared": len(out["nonpar"]),
        "measurable": sum(d["measurable"] for d in out["nonpar"]),
        "min_nonpar_providers": MIN_NONPAR_PROVIDERS,
        "cells": int(nonpar["n_matched_cells"].sum()),
        "allowed": round(matched, 2),
        "share_n": round(float(nonpar["unpaid_nonpar"].map(num).sum()) / matched, 5),
        "share_y": round(float(nonpar["unpaid_expected"].map(num).sum()) / matched, 5),
    }

    # ── Hero 3: Lorenz curve + Gini ─────────────────────────────────────────
    lz = jcode[["cum_share_providers", "cum_share_drug"]].copy()
    lz["x"] = lz["cum_share_providers"].map(num)
    lz["y"] = lz["cum_share_drug"].map(num)
    lz = lz.dropna(subset=["x", "y"]).sort_values("x")
    # Gini from the FULL curve, then downsample only what gets drawn.
    gini = gini_from_lorenz(lz["x"].tolist(), lz["y"].tolist())
    small = downsample(lz, LORENZ_POINTS)
    out["lorenz"] = [{"x": round(r.x, 5), "y": round(r.y, 5)}
                     for r in small.itertuples()]

    top_pct = {}
    for frac in (0.01, 0.05, 0.10):
        cut = lz[lz["x"] >= 1.0 - frac]
        if not cut.empty:
            top_pct[f"top{int(frac * 100)}"] = round(1.0 - float(cut["y"].iloc[0]), 5)

    out["jcode_top"] = [
        {"hcpcs": r["hcpcs_cd"],
         "desc": (r.get("hcpcs_desc") or "")[:90],
         "pymt": rnd(r["national_mdcr_pymt"]),
         "providers": rnd(r.get("n_providers"), 0)}
        for _, r in dhcpcs[dhcpcs["is_drug"] == True]  # noqa: E712
            .assign(_p=lambda d: d["national_mdcr_pymt"].map(num))
            .nlargest(25, "_p").iterrows()
    ]

    # ── Hero 4: credentials markup cliff ────────────────────────────────────
    TIERS = {
        "md": "Physician_MD_DO_markup",
        "np": "Nurse_Practitioner_markup",
        "pa": "Physician_Assistant_markup",
        "spec": "Specialist_markup",
    }
    present = {k: v for k, v in TIERS.items() if v in cred.columns}
    if not present:
        raise SystemExit(f"FAIL: no tier markup columns in credentials mart. "
                         f"Present: {list(cred.columns)}")
    cred = cred.copy()
    cred["_svcs"] = cred.get(
        "Physician_MD_DO_svcs", pd.Series([0] * len(cred))
    ).map(lambda v: num(v) or 0)

    def cred_row(r):
        row = {"hcpcs": r["hcpcs_cd"],
               "desc": (r.get("hcpcs_desc") or "")[:90],
               "shared": bool(r["is_shared_e_and_m"])}
        row.update({k: rnd(r.get(col), 3) for k, col in present.items()})
        return row

    shared = cred[cred["is_shared_e_and_m"] == True]  # noqa: E712
    rest = cred[cred["is_shared_e_and_m"] != True].nlargest(50, "_svcs")  # noqa: E712
    out["credentials"] = [cred_row(r) for _, r in shared.iterrows()] + \
                         [cred_row(r) for _, r in rest.iterrows()]
    out["credential_tiers"] = list(present.keys())
    out["em_averages"] = em_averages(shared["hcpcs_cd"])

    # ── Hero 5: site-neutral counterfactual ─────────────────────────────────
    site = site.copy()
    site["_sav"] = site["_sav"] if "_sav" in site else site["site_neutral_savings"].map(num)
    site["_ratio"] = site["site_ratio"].map(num)
    site["_svcs"] = site["F_svcs"].map(lambda v: num(v) or 0)
    pos = float(site.loc[site["_sav"] > 0, "_sav"].sum())
    neg = float(site.loc[site["_sav"] < 0, "_sav"].sum())

    def site_row(r):
        return {"hcpcs": r["hcpcs_cd"], "desc": (r.get("hcpcs_desc") or "")[:90],
                "f_pymt": rnd(r["F_pymt"]), "o_pymt": rnd(r["O_pymt"]),
                "f_svcs": rnd(r["_svcs"], 0), "ratio": rnd(r["_ratio"], 3),
                "savings": rnd(r["_sav"])}

    # Scatter shows the HIGHEST-VOLUME codes, not the extremes -- the mainstream
    # pattern is the finding, and ranking by savings would show only the tails.
    out["site_scatter"] = [site_row(r) for _, r in site.nlargest(60, "_svcs").iterrows()]
    # Bars show both directions, because most codes point the other way.
    out["site_bar_pos"] = [site_row(r) for _, r in site.nlargest(12, "_sav").iterrows()]
    out["site_bar_neg"] = [site_row(r) for _, r in site.nsmallest(12, "_sav").iterrows()]
    out["site_stats"] = {
        "n_codes": int(len(site)),
        "f_gt_o": int((site["_ratio"] > 1).sum()),
        "o_gt_f": int((site["_ratio"] < 1).sum()),
        "pos": round(pos, 2), "neg": round(neg, 2), "net": round(pos + neg, 2),
        "median_ratio": rnd(site["_ratio"].median(), 2),
    }

    # ── Detail table: top drug-dependent providers ──────────────────────────
    jd = jcode.copy()
    jd["_drug"] = jd["drug_mdcr_pymt"].map(num)
    jd["_share"] = jd["drug_share"].map(num)
    dep = jd[(jd["_share"].notna()) & (jd["_share"] > 0.60)].nlargest(200, "_drug")
    out["providers"] = [
        {"npi": str(r["npi"]), "specialty": r.get("specialty") or "",
         "state": r.get("state_abrvtn") or "",
         "drug_pymt": rnd(r["_drug"]), "total_pymt": rnd(r["total_mdcr_pymt"]),
         "share": rnd(r["_share"], 4)}
        for _, r in dep.iterrows()
    ]

    # ── KPI ribbon ──────────────────────────────────────────────────────────
    dgeo = dgeo.copy()
    dgeo["_pymt"] = dgeo["total_mdcr_pymt"].map(num)
    dgeo["_prov"] = dgeo["n_providers"].map(num)
    status = dprov["participation_status"].value_counts()
    out["kpi"] = {
        "total_mdcr_pymt": round(float(dgeo["_pymt"].fillna(0).sum()), 2),
        "n_providers": int(len(dprov)),
        "n_hcpcs": int(len(dhcpcs)),
        "n_geographies": int(len(dgeo)),
        "gini": round(gini, 3),
        # The flag belongs to a provider x procedure x setting, so a provider can be both.
        "participation": {k: int(status.get(k, 0)) for k in ("always", "mixed", "never")},
        "unknown_credential": int((dprov["provider_tier"] == "Other/Unknown").sum()),
        "drug_dependent_providers": int((jd["_share"] > 0.60).sum()),
        "n_drug_providers": int(jd["_drug"].notna().sum()),
        **({"lorenz_" + k: v for k, v in top_pct.items()}),
    }

    # ── Trend: one row per loaded year ──────────────────────────────────────
    shares = ("np_visit_share", "pa_visit_share", "drug_gini", "drug_top1_share",
              "coverage_pymt", "coverage_drug_pymt")
    dollars = ("total_pymt", "drug_pymt", "national_pymt", "national_drug_pymt")
    out["trend"] = [
        {"year": int(r["source_year"]), "n_records": int(r["n_records"]),
         "n_providers": int(r["n_providers"]), "office_visits": rnd(r["office_visits"], 0),
         **{c: rnd(r[c], 5) for c in shares}, **{c: rnd(r[c]) for c in dollars}}
        for _, r in trend.iterrows()
    ]

    OUT.parent.mkdir(exist_ok=True)
    payload = json.dumps(out, separators=(",", ":"))
    OUT.write_text(payload)
    kb = OUT.stat().st_size / 1024
    print(f"\nWrote {OUT.relative_to(REPO)} — {kb:.1f} KB")
    for key in out:
        v = out[key]
        print(f"  {key:<18} {len(v) if isinstance(v, list) else 'obj'}")
    if kb > 400:
        print(f"\nWARNING: {kb:.0f} KB exceeds the 400 KB budget.")
    inject_into_index(payload)

    # Keep the two surfaces in lockstep: the static payload and the Parquet cubes
    # are generated from the same Gold layer in one command, so they cannot drift.
    print("\nBuilding the explorer Parquet surface…")
    build = subprocess.run(
        [sys.executable, str(REPO / "pipeline" / "build_explorer_data.py")]
    )
    if build.returncode != 0:
        print(f"FAIL: build_explorer_data.py exited {build.returncode}")
        return 1

    page_facts.main()

    print("\nVerifying explorer/payload parity…")
    verify = subprocess.run(
        [sys.executable, str(REPO / "pipeline" / "verify_explorer_parity.py")]
    )
    if verify.returncode != 0:
        print(f"FAIL: verify_explorer_parity.py exited {verify.returncode}")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
