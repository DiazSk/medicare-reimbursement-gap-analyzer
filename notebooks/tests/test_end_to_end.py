"""The real notebooks, run by the real runner, on files shaped like a CMS release."""

import csv
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from conftest import GEO_ROWS, ROWS, raw_row

REPO = Path(__file__).resolve().parents[2]
TABLES = {
    "provider_year", "dim_provider", "dim_hcpcs", "dim_geography", "fact_provider_service",
    "ref_national_totals", "ref_basket", "gold_trend_yearly", "gold_hero_geo_arbitrage",
    "gold_hero_non_par_premium", "gold_hero_jcode_concentration", "gold_hero_credentials_markup",
    "gold_hero_site_neutral"}


def release(root: Path, year: int, rows, claimed_rows=None):
    """Put a year in landing the way pipeline/ingest.py leaves it."""
    from utils.columns import COLUMNS

    for dataset, data in {"provider_service": rows, "geography_service": GEO_ROWS}.items():
        folder = root / "landing" / dataset / str(year)
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / "cms.csv").open("w", newline="") as fh:
            writer = csv.DictWriter(fh, COLUMNS[dataset])
            writer.writeheader()
            writer.writerows(data)
        body = (folder / "cms.csv").read_bytes()
        (folder / "release.json").write_text(json.dumps({
            "dataset": dataset, "source_year": year, "url": "http://cms/f.csv",
            "modified": "2026-01-01", "file": "cms.csv", "bytes": len(body),
            "sha256": hashlib.sha256(body).hexdigest(), "rows": claimed_rows or len(data)}))


def run_pipeline(root: Path, year: int, *args: str):
    env = {k: v for k, v in os.environ.items() if k != "PYSPARK_SUBMIT_ARGS"}
    env.update(LAKEHOUSE_LOCAL_ROOT=str(root), LAKEHOUSE_RUN_LOG=str(root / "run.log"),
               LAKEHOUSE_SHUFFLE_PARTITIONS="2")
    return subprocess.run([sys.executable, str(REPO / "pipeline" / "run_local.py"),
                           "--year", str(year), *args],
                          env=env, capture_output=True, text=True, timeout=300)


def table(root, path):
    from deltalake import DeltaTable
    return DeltaTable(str(root / path)).to_pyarrow_table().to_pylist()


def ok(run):
    assert run.returncode == 0, run.stdout[-3000:] + run.stderr[-3000:]
    return run


def fact_totals(root):
    totals = {}
    for r in table(root, "gold/fact_provider_service"):
        n, paid = totals.get(r["source_year"], (0, 0))
        totals[r["source_year"]] = (n + 1, paid + r["Tot_Mdcr_Pymt_Amt"])
    return totals


def test_years_load_in_any_order_and_reload_without_side_effects(tmp_path):
    release(tmp_path, 2024, ROWS)
    ok(run_pipeline(tmp_path, 2024, "--drop-landing"))
    assert {p.name for p in (tmp_path / "gold").iterdir()} == TABLES
    assert not list(tmp_path.glob("landing/*/2024/*.csv"))
    first = fact_totals(tmp_path)
    assert first[2024][0] == len(ROWS) - 1                       # one non-US row

    # An older year arrives later. Provider 2 was in another state then.
    release(tmp_path, 2022, [{**r, "Rndrng_Prvdr_State_Abrvtn": "FL"}
                             if r["Rndrng_NPI"] == "2" else r for r in ROWS])
    ok(run_pipeline(tmp_path, 2022))
    assert fact_totals(tmp_path)[2024] == first[2024]
    moved = sorted((r["valid_from_year"], r["valid_to_year"], r["state_abrvtn"])
                   for r in table(tmp_path, "gold/dim_provider") if r["npi"] == "2")
    assert moved == [(2022, 2023, "FL"), (2024, None, "NY")]

    # Same release again: Bronze is skipped and every total is identical.
    before = fact_totals(tmp_path)
    core = ("00", "01", "02", "03", "99")                        # marts add time, not proof
    again = ok(run_pipeline(tmp_path, 2022, *core))
    assert "Bronze already holds" in again.stdout and "loaded" not in again.stdout
    assert fact_totals(tmp_path) == before

    # CMS republishes 2022 with one more provider: 2022 changes, 2024 does not.
    release(tmp_path, 2022, [*ROWS, raw_row("9")])
    ok(run_pipeline(tmp_path, 2022, *core))
    after = fact_totals(tmp_path)
    assert after[2022][0] == before[2022][0] + 1 and after[2024] == before[2024]
    assert len(table(tmp_path, "ops/ingestion_log")) == 5        # 2 + 2, then provider file only
    assert all(r["passed"] for r in table(tmp_path, "ops/dq_results"))


def test_bad_file_fails_the_run_and_leaves_a_record(tmp_path):
    release(tmp_path, 2024, [*ROWS, ROWS[2]])     # small enough to stay under national
    run = run_pipeline(tmp_path, 2024, "00", "01", "02", "03", "99")
    assert run.returncode != 0
    failed = {r["check"] for r in table(tmp_path, "ops/dq_results") if not r["passed"]}
    assert failed == {"fact_grain_unique"}


def test_a_short_load_is_not_logged_and_the_raw_file_survives(tmp_path):
    release(tmp_path, 2024, ROWS, claimed_rows=99)
    run = run_pipeline(tmp_path, 2024, "--drop-landing", "00")
    assert run.returncode != 0 and "the verified file has 99" in run.stdout
    assert not (tmp_path / "ops" / "ingestion_log").exists()
    assert list(tmp_path.glob("landing/provider_service/2024/*.csv"))
