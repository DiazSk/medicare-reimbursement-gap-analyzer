"""The third storage target, and the rule that decides whether a year is finished."""

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

NOTEBOOKS = Path(__file__).resolve().parents[1]


def resolve(**env):
    """paths.py reads the environment once at import, so each target needs a fresh process."""
    code = ("import importlib.util as u, json; s = u.spec_from_file_location('p', 'utils/paths.py');"
            "p = u.module_from_spec(s); s.loader.exec_module(p);"
            "print(json.dumps([p.GOLD('fact'), p.GOLD('gold_trend_yearly'), p.SILVER_PHYSICIAN,"
            " p.INGESTION_LOG, p.LANDING('geo', 2024)]))")
    clean = {k: v for k, v in os.environ.items()
             if k not in ("LAKEHOUSE_LOCAL_ROOT", "AZURE_STORAGE_ACCOUNT")}
    done = subprocess.run([sys.executable, "-c", code], cwd=NOTEBOOKS, env={**clean, **env},
                          capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


def test_databricks_uses_table_names_and_a_volume():
    assert resolve(LAKEHOUSE_SCHEMA="workspace.medicare_dev") == [
        "gold_fact", "gold_trend_yearly", "silver_physician_by_provider_service",
        "ops_ingestion_log", "/Volumes/workspace/medicare_dev/landing/geo/2024"]


def test_local_and_azure_use_paths():
    assert resolve(LAKEHOUSE_LOCAL_ROOT="/lake")[0] == "/lake/gold/fact/"
    assert resolve(AZURE_STORAGE_ACCOUNT="x")[0].startswith("abfss://gold@")


@pytest.mark.parametrize("schema", ["medicare", "a.b; DROP SCHEMA c", "a.b.c"])
def test_a_malformed_schema_never_reaches_sql(monkeypatch, schema):
    from utils import session

    class Widgets:
        def text(self, *_): pass
        def get(self, _): return schema

    monkeypatch.setattr(session, "CATALOG_MODE", True)
    with pytest.raises(ValueError, match="catalog.schema"):
        session.connect(None, type("D", (), {"widgets": Widgets()}))


def test_a_year_is_finished_only_if_the_last_table_was_written_after_bronze(spark, tmp_path):
    from pyspark.sql import functions as F

    from utils.io import finished, write_year

    path, now = str(tmp_path / "last"), datetime.now()
    before, after = now - timedelta(hours=1), now + timedelta(hours=1)
    assert not finished(spark, path, 2024, before)            # the table does not exist
    write_year(spark.range(1).withColumn("source_year", F.lit(2024)), path, 2024)
    assert finished(spark, path, 2024, before)
    assert not finished(spark, path, 2024, after)             # Bronze is newer
    assert not finished(spark, path, 2023, before)            # another year
