"""The real notebooks, run by the real runner, on a CSV shaped like the CMS file."""

import csv
import os
import subprocess
import sys
from pathlib import Path

from conftest import ROWS

REPO = Path(__file__).resolve().parents[2]


def run_pipeline(root: Path, rows, *notebooks: str):
    from utils.schemas import CMS_RAW_SCHEMA

    names = [f.name for f in CMS_RAW_SCHEMA.fields]
    (root / "bronze").mkdir(parents=True, exist_ok=True)
    with (root / "bronze" / "cms.csv").open("w", newline="") as fh:
        writer = csv.DictWriter(fh, names)
        writer.writeheader()
        writer.writerows(rows)
    env = {k: v for k, v in os.environ.items() if k != "PYSPARK_SUBMIT_ARGS"}
    env.update(LAKEHOUSE_LOCAL_ROOT=str(root), LAKEHOUSE_RUN_LOG=str(root / "run.log"),
               LAKEHOUSE_SHUFFLE_PARTITIONS="2")
    return subprocess.run([sys.executable, str(REPO / "pipeline" / "run_local.py"), *notebooks],
                          env=env, capture_output=True, text=True, timeout=300)


def table(root, path):
    from deltalake import DeltaTable
    return DeltaTable(str(root / path)).to_pyarrow_table().to_pylist()


def test_good_file_builds_every_table(tmp_path):
    run = run_pipeline(tmp_path, ROWS)
    assert run.returncode == 0, run.stdout[-3000:] + run.stderr[-3000:]
    built = {p.name for p in (tmp_path / "gold").iterdir()}
    assert built == {
        "dim_provider", "dim_hcpcs", "dim_geography", "fact_provider_service",
        "gold_hero_geo_arbitrage", "gold_hero_non_par_premium", "gold_hero_jcode_concentration",
        "gold_hero_credentials_markup", "gold_hero_site_neutral"}
    assert len(table(tmp_path, "gold/fact_provider_service")) == len(ROWS) - 1   # one non-US
    assert all(r["passed"] for r in table(tmp_path, "ops/dq_results"))


def test_bad_file_fails_the_run_and_leaves_a_record(tmp_path):
    run = run_pipeline(tmp_path, [*ROWS, ROWS[0]], "01", "02", "03", "99")
    assert run.returncode != 0
    assert "fact_grain_unique" in run.stdout
    failed = {r["check"] for r in table(tmp_path, "ops/dq_results") if not r["passed"]}
    assert failed == {"fact_grain_unique"}
