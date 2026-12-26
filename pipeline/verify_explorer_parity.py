#!/usr/bin/env python
"""Prove the Parquet cubes reproduce the validated static payload.

The static docs/data.json came from the Gold MARTS, which apply filters. A cube
query that omits one produces plausible numbers that are quietly wrong. This
script runs the live SQL against the cubes and compares to data.json.

Usage:  .venv-local/bin/python pipeline/verify_explorer_parity.py
"""

import json
import sys
from pathlib import Path

import duckdb

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "docs" / "data"
BUILDER = REPO / "pipeline" / "build_explorer_data.py"
PAYLOAD = json.loads((REPO / "docs" / "data.json").read_text())

failures = []


def check(label, got, want, tol=0.01):
    ok = abs(float(got) - float(want)) <= tol
    print(f"  {'PASS' if ok else 'FAIL'}  {label}: got {got:,.2f} want {want:,.2f}")
    if not ok:
        failures.append(label)


# A green run against stale files is worse than none, so check they came from this builder.
sys.path.insert(0, str(REPO / "pipeline"))
from build_explorer_data import freshness_verdict  # noqa: E402

fresh_ok, fresh_msg = freshness_verdict(DATA, BUILDER)
print(f"  {'PASS' if fresh_ok else 'FAIL'}  freshness: {fresh_msg}")
if not fresh_ok:
    failures.append("freshness")

con = duckdb.connect()
# Every file the builder ships gets a check below.
for name in ("cube_dims", "cube_code", "cube_code_h4", "participation_cells", "cohorts",
             "providers_drug", "cube_full", "providers"):
    con.execute(
        f"CREATE VIEW {name} AS SELECT * FROM read_parquet('{DATA / (name + '.parquet')}')"
    )

# KPI: total Medicare paid, unfiltered.
check(
    "total medicare paid",
    con.execute("SELECT SUM(Tot_Mdcr_Pymt_Amt_sum) FROM cube_dims").fetchone()[0],
    PAYLOAD["kpi"]["total_mdcr_pymt"],
)

# The same total from cube_full, the finest grain.
check(
    "total medicare paid (cube_full)",
    con.execute("SELECT SUM(Tot_Mdcr_Pymt_Amt_sum) FROM cube_full").fetchone()[0],
    PAYLOAD["kpi"]["total_mdcr_pymt"],
)

# The provider file against the KPI ribbon's provider count.
check(
    "distinct providers (providers.parquet)",
    con.execute("SELECT COUNT(DISTINCT npi) FROM providers").fetchone()[0],
    PAYLOAD["kpi"]["n_providers"],
    tol=0.5,
)

# Hero 1: NY geographic premium. Requires BOTH the basket restriction and the
# paid-minus-standardized definition.
ny_static = sum(r["premium"] for r in PAYLOAD["geo"] if r["state"] == "NY")
check(
    "hero1 NY geo premium",
    con.execute("""
        SELECT SUM(Tot_Mdcr_Pymt_Amt_sum) - SUM(Tot_Mdcr_Stdzd_Amt_sum)
        FROM cube_dims WHERE state_abrvtn = 'NY' AND in_top50_basket
    """).fetchone()[0],
    ny_static,
    # The mart rounds each cell to the cent, which moves the total by well under a dollar.
    tol=1.00,
)

# Hero 2: the unpaid share on each side, over matched services.
share_n, share_y, cells = con.execute("""
    SELECT SUM(allowed_nonpar - paid_nonpar) / SUM(allowed_nonpar),
           SUM(allowed_nonpar * (1 - paid_par / allowed_par)) / SUM(allowed_nonpar),
           COUNT(*)
    FROM participation_cells
""").fetchone()
stats = PAYLOAD["nonpar_stats"]
check("hero2 unpaid share, non-participating (%)", share_n * 100, stats["share_n"] * 100, tol=0.001)
check("hero2 unpaid share, participating (%)", share_y * 100, stats["share_y"] * 100, tol=0.001)
check("hero2 matched services", cells, stats["cells"], tol=0)

# Hero 2: the badge reads a count per specialty, so compare every one of them. A total could
# match while the individual counts were wrong.
published = {r["specialty"]: r["n_n"] for r in PAYLOAD["nonpar"]}
counted = dict(con.execute(
    "SELECT k1, n_providers FROM cohorts WHERE grain = 'h2' AND k2 = 'False'").fetchall())
check("hero2 specialties with a wrong provider count",
      sum(counted.get(s) != n for s, n in published.items()), 0, tol=0)

# Hero 4: only rows with 25+ services count, which no aggregate can filter afterwards, so it
# has its own cube.
check(
    "hero4 markup: 99213 Physician (MD/DO)",
    con.execute("""
        SELECT SUM(Tot_Sbmtd_Chrg_sum) / SUM(Tot_Mdcr_Alowd_Amt_sum)
        FROM cube_code_h4
        WHERE hcpcs_cd = '99213' AND provider_tier = 'Physician (MD/DO)'
    """).fetchone()[0],
    next(r for r in PAYLOAD["credentials"] if r["hcpcs"] == "99213")["md"],
    tol=0.001,
)

# Hero 5: how many codes pay the physician less in a facility, and the net difference. The net
# is what notices a code billed in different units: those pay more in a facility, so the count
# alone stays right without them.
fewer, net = con.execute("""
    WITH per_code AS (
        SELECT hcpcs_cd,
               SUM(CASE WHEN place_of_srvc='F' THEN Tot_Mdcr_Pymt_Amt_sum END) AS f_pymt,
               SUM(CASE WHEN place_of_srvc='F' THEN Tot_Srvcs_sum END)         AS f_svcs,
               SUM(CASE WHEN place_of_srvc='O' THEN Tot_Mdcr_Pymt_Amt_sum END) AS o_pymt,
               SUM(CASE WHEN place_of_srvc='O' THEN Tot_Srvcs_sum END)         AS o_svcs,
               SUM(CASE WHEN place_of_srvc='F' THEN Tot_Bene_Day_Srvcs_sum END) AS f_days,
               SUM(CASE WHEN place_of_srvc='O' THEN Tot_Bene_Day_Srvcs_sum END) AS o_days
        FROM cube_code GROUP BY hcpcs_cd
    ), rates AS (
        -- Compared at the cent, like the mart: a smaller gap is a tie, not a win for either.
        SELECT ROUND(f_pymt / f_svcs, 2) AS f, ROUND(o_pymt / o_svcs, 2) AS o, f_svcs
        FROM per_code
        WHERE f_svcs >= 1000 AND o_svcs >= 1000
          AND (f_svcs / f_days) / (o_svcs / o_days) BETWEEN 0.2 AND 5
    )
    SELECT COUNT(*) FILTER (f < o), SUM((f - o) * f_svcs) FROM rates
""").fetchone()
check("hero5 codes paying less in a facility", fewer, PAYLOAD["site_stats"]["o_gt_f"], tol=0)
check("hero5 net difference ($)", net, PAYLOAD["site_stats"]["net"], tol=1.00)

print()
if failures:
    print(f"PARITY FAILED: {failures}")
    if [f for f in failures if f != "freshness"]:
        print("A cube and its Gold mart apply different filters.")
    sys.exit(1)
print("PARITY PASSED -- cubes reproduce the validated static payload.")
