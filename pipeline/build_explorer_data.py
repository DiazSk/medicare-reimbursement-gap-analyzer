#!/usr/bin/env python
"""Build the Parquet files the dashboard queries in the browser, for the latest year.

Each file is an aggregate of the Gold fact table, small enough to ship with the page.
pipeline/verify_explorer_parity.py proves they reproduce the published numbers.

Usage:  .venv-local/bin/python pipeline/build_explorer_data.py
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc

REPO = Path(__file__).resolve().parent.parent
OUT_DIR = REPO / "docs" / "data"
REBUILD_CMD = "`.venv-local/bin/python pipeline/build_explorer_data.py`"

# ── build manifest ──────────────────────────────────────────────────────────
# The gate asks whether this script changed since the files were built. It compares a hash
# of the source, because git rewrites every timestamp on clone, checkout and merge.
MANIFEST_NAME = "build-manifest.json"


def builder_sha256(builder_path: Path | None = None) -> str:
    """SHA-256 of the builder's own source bytes."""
    return hashlib.sha256((builder_path or Path(__file__).resolve()).read_bytes()).hexdigest()


def write_manifest(data_dir: Path, artifact_names, payload_generated=None) -> Path:
    path = data_dir / MANIFEST_NAME
    path.write_text(json.dumps({
        "builder": "pipeline/build_explorer_data.py",
        "builder_sha256": builder_sha256(),
        "artifacts": sorted(artifact_names),
        # For information only: which published payload these files sit beside.
        "payload_generated": payload_generated,
    }, indent=2) + "\n")
    return path


def freshness_verdict(data_dir: Path, builder_path: Path) -> tuple[bool, str]:
    """(ok, message) for the gate. Every failure names the fix, not just the fact."""
    path = data_dir / MANIFEST_NAME
    if not path.exists():
        return False, f"{MANIFEST_NAME} is missing -- re-run {REBUILD_CMD}"
    try:
        manifest = json.loads(path.read_text())
    except json.JSONDecodeError as exc:
        return False, f"{MANIFEST_NAME} is not valid JSON ({exc}) -- re-run {REBUILD_CMD}"

    recorded, current = manifest.get("builder_sha256"), builder_sha256(builder_path)
    if recorded != current:
        return False, (f"{builder_path.name} has changed since these artifacts were built "
                       f"(recorded {str(recorded)[:12]}, current {current[:12]}) -- "
                       f"re-run {REBUILD_CMD}")
    artifacts = manifest.get("artifacts", [])
    absent = [n for n in artifacts if not (data_dir / f"{n}.parquet").exists()]
    if absent:
        return False, f"manifest lists {absent} but the Parquet is absent -- re-run {REBUILD_CMD}"
    return True, (f"{builder_path.name} unchanged since these artifacts were built "
                  f"({current[:12]}); all {len(artifacts)} artifacts present")


# ── cubes ───────────────────────────────────────────────────────────────────
# in_top50_basket is a grouping column because cube_dims has no hcpcs_cd: once aggregated,
# nothing else could tell hero 1's fixed basket from the other codes.
DIMS = ["specialty", "provider_tier", "state_abrvtn", "ruca_bucket", "is_rural",
        "is_participating", "is_drug", "place_of_srvc", "in_top50_basket", "hcpcs_cd"]
MEASURES = [(m, "sum") for m in ("Tot_Benes", "Tot_Srvcs", "Tot_Sbmtd_Chrg",
                                 "Tot_Mdcr_Alowd_Amt", "Tot_Mdcr_Pymt_Amt", "Tot_Mdcr_Stdzd_Amt")]
# Hero 5 also needs to know how many units each setting bills per patient per day.
CODE_MEASURES = [*MEASURES, ("Tot_Bene_Day_Srvcs", "sum")]
FACT_COLUMNS = ["npi", *[d for d in DIMS if d != "in_top50_basket"], *[m for m, _ in CODE_MEASURES]]

# Exact distinct-provider counts at the grains the sample-size badges need. The cubes drop
# npi, and adding per-cell counts would count a provider once per cell they appear in.
COHORT_GRAINS = {
    "h1": ["state_abrvtn", "ruca_bucket", "in_top50_basket"],
    "h2": ["specialty", "is_participating"],
    "h4": ["hcpcs_cd", "provider_tier"],
    "h5": ["hcpcs_cd", "place_of_srvc"],
}


def tighten(table: pa.Table) -> pa.Table:
    """Cast to the compact types the browser reads.

    Money is float64: float32 sums drift by over $100. Services are too, because drug units
    are fractional and an integer would drop the fraction.
    """
    fields = []
    for f in table.schema:
        if pa.types.is_string(f.type) or pa.types.is_large_string(f.type):
            fields.append(pa.field(f.name, pa.dictionary(pa.int32(), pa.string())))
        elif f.name == "Tot_Benes_sum" or f.name == "n_providers":
            fields.append(pa.field(f.name, pa.int64()))
        elif pa.types.is_decimal(f.type) or f.name.endswith("_sum"):
            fields.append(pa.field(f.name, pa.float64()))
        else:
            fields.append(f)
    return table.cast(pa.schema(fields))


def build_cube(fact: pa.Table, dims: list[str], measures=MEASURES) -> pa.Table:
    """Group the fact to `dims` and sum every measure."""
    return tighten(fact.group_by(list(dims)).aggregate(measures))


def build_cohorts(fact: pa.Table) -> pa.Table:
    """grain, k1, k2, k3, n_providers: distinct NPIs in each cell of each grain."""
    rows = []
    for grain, keys in COHORT_GRAINS.items():
        counted = fact.group_by(keys).aggregate([("npi", "count_distinct")]).to_pylist()
        for r in counted:
            k = [str(r[name]) for name in keys] + [None] * (3 - len(keys))
            rows.append({"grain": grain, "k1": k[0], "k2": k[1], "k3": k[2],
                         "n_providers": r["npi_count_distinct"]})
    return tighten(pa.Table.from_pylist(rows))


def build_participation_cells(fact: pa.Table) -> pa.Table:
    """Hero 2's matched cells: one row per specialty x code x setting that has both a
    participating and a non-participating record. Same rule as transforms.participation_gap."""
    keys = ["specialty", "hcpcs_cd", "place_of_srvc"]
    sums = {}
    for flag, name in ((True, "par"), (False, "nonpar")):
        side = fact.filter(pc.equal(fact["is_participating"], flag)).group_by(keys).aggregate(
            [("Tot_Mdcr_Alowd_Amt", "sum"), ("Tot_Mdcr_Pymt_Amt", "sum")])
        side = side.rename_columns([*keys, f"allowed_{name}", f"paid_{name}"])
        sums[name] = side.filter(pc.greater(side[f"allowed_{name}"], 0))
    return tighten(sums["nonpar"].join(sums["par"], keys, join_type="inner"))


def write_parquet(table: pa.Table, path: Path) -> int:
    """Write with the standard compact options; return bytes written."""
    import pyarrow.parquet as pq

    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, path, compression="zstd", compression_level=19, use_dictionary=True)
    return path.stat().st_size


def load_fact() -> pa.Table:
    """One year of the Gold fact, with hero 1's stored basket attached as a flag."""
    os.environ["DATA_LOADER_STRICT"] = "1"      # never publish an empty file
    sys.path.insert(0, str(REPO / "dashboard"))
    from utils import data_loader as dl

    fact = dl.load_fact_arrow(FACT_COLUMNS)
    basket = pa.array(dl.load_ref_basket()["hcpcs_cd"].tolist(), pa.string())
    return fact.append_column("in_top50_basket", pc.is_in(fact["hcpcs_cd"], value_set=basket))


def main() -> int:
    fact = load_fact()
    print(f"fact: {fact.num_rows:,} rows")

    code_dims = ["hcpcs_cd", "provider_tier", "place_of_srvc", "is_drug"]
    prov_dims = ["npi", "specialty", "state_abrvtn", "provider_tier", "is_participating", "is_drug"]
    # Hero 4 counts only rows with 25+ services. That is a filter on source rows, so it cannot
    # be applied to an aggregate afterwards and needs its own cube.
    h4_rows = fact.filter(pc.greater_equal(fact["Tot_Srvcs"].cast(pa.float64()), 25))
    # Hero 3 excludes providers whose drug payments net to zero, after grouping.
    drug = build_cube(fact.filter(fact["is_drug"]), prov_dims)

    artifacts = {
        # Loaded when live mode is switched on
        "cube_dims": build_cube(fact, [d for d in DIMS if d != "hcpcs_cd"]),
        "cube_code": build_cube(fact, code_dims, CODE_MEASURES),
        "cube_code_h4": build_cube(h4_rows, code_dims),
        "participation_cells": build_participation_cells(fact),
        "cohorts": build_cohorts(fact),
        # Loaded when hero 3 is filtered: its curve needs one row per provider
        "providers_drug": drug.filter(pc.greater(drug["Tot_Mdcr_Pymt_Amt_sum"], 0)),
        # Read in ranges by the explorer page only
        "cube_full": build_cube(fact, DIMS),
        "providers": build_cube(fact, prov_dims),
    }

    total = 0
    for name, table in artifacts.items():
        written = write_parquet(table, OUT_DIR / f"{name}.parquet")
        total += written
        print(f"  {name:<20} {table.num_rows:>9,} rows  {written / 1e6:>7.2f} MB")
    print(f"\nTotal {total / 1e6:.1f} MB in {OUT_DIR.relative_to(REPO)}")

    payload = REPO / "docs" / "data.json"
    generated = (json.loads(payload.read_text())["meta"]["generated"]
                 if payload.exists() else None)
    write_manifest(OUT_DIR, artifacts, generated)
    print("Commit docs/data only when the Gold layer changed: Parquet bytes differ from run to "
          "run even when the data does not.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
