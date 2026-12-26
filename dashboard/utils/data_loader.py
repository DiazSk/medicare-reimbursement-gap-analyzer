"""Load Gold Delta tables for the dashboards and the publishing scripts.

Reads one year of each yearly table: ``DATA_YEAR`` if set, else the latest year in
``gold_trend_yearly``, which is the last table a year's run writes.

The root is ``LAKEHOUSE_LOCAL_ROOT``, or ``data/v2`` in this repo when that exists, else
the ADLS account the project was first deployed on (credentials from ``.env``; that
subscription is retired).

A failed load returns an empty DataFrame so a dashboard can show a message instead of
crashing. ``DATA_LOADER_STRICT=1`` raises instead; the publishing scripts set it, because an
empty frame there would publish an empty page.
"""

from __future__ import annotations

import logging
import os
from functools import lru_cache
from pathlib import Path

import pandas as pd
import pyarrow as pa

logger = logging.getLogger(__name__)
REPO = Path(__file__).resolve().parents[2]
AZURE_VARS = {
    "azure_storage_account_name": "AZURE_STORAGE_ACCOUNT",
    "azure_tenant_id": "AZURE_TENANT_ID",
    "azure_client_id": "AZURE_CLIENT_ID",
    "azure_client_secret": "AZURE_CLIENT_SECRET",
}


def local_root() -> str | None:
    root = os.getenv("LAKEHOUSE_LOCAL_ROOT")
    if root:
        return root.rstrip("/")
    default = REPO / "data" / "v2"
    return str(default) if (default / "gold").is_dir() else None


def _azure_options() -> dict[str, str]:
    try:
        from dotenv import load_dotenv
        load_dotenv(REPO / ".env", override=False)
    except ImportError:
        pass
    missing = [v for v in AZURE_VARS.values() if not os.getenv(v)]
    if missing:
        raise RuntimeError(f"No local lakehouse, and these are unset for ADLS: {missing}")
    return {option: os.environ[v] for option, v in AZURE_VARS.items()}


def _table(name: str, container: str = "gold"):
    from deltalake import DeltaTable

    root = local_root()
    if root:
        return DeltaTable(f"{root}/{container}/{name}")
    options = _azure_options()
    account = options["azure_storage_account_name"]
    return DeltaTable(f"abfss://{container}@{account}.dfs.core.windows.net/{name}",
                      storage_options=options)


@lru_cache(maxsize=1)
def data_year() -> int:
    """The year every loader below reads."""
    if os.getenv("DATA_YEAR"):
        return int(os.environ["DATA_YEAR"])
    years = _table("gold_trend_yearly").to_pyarrow_table(columns=["source_year"])
    return max(years["source_year"].to_pylist())


def _year_filter(table):
    if "source_year" in table.metadata().partition_columns:
        return [("source_year", "=", str(data_year()))]
    return None


def floats(rows: pa.Table) -> pa.Table:
    """DECIMAL to float64. pandas holds DECIMAL as Python objects, which it cannot rank or plot."""
    return rows.cast(pa.schema([
        f.with_type(pa.float64()) if pa.types.is_decimal(f.type) else f for f in rows.schema]))


@lru_cache(maxsize=None)
def _load(name: str, container: str = "gold", every_year: bool = False) -> pd.DataFrame:
    try:
        table = _table(name, container)
        rows = table.to_pyarrow_table(partitions=None if every_year else _year_filter(table))
        return floats(rows).to_pandas()
    except Exception as exc:  # noqa: BLE001 - the UI shows a message instead of crashing
        if os.getenv("DATA_LOADER_STRICT") == "1":
            raise
        logger.warning("Could not load %s: %s. Run pipeline/run_local.py first.", name, exc)
        return pd.DataFrame()


def load_provider_year() -> pd.DataFrame:
    """One row per NPI for the year: attributes, participation status and totals."""
    return _load("provider_year")


def load_dim_provider() -> pd.DataFrame:
    """Every version of every provider (SCD type 2), across all years."""
    return _load("dim_provider")


def load_dim_hcpcs() -> pd.DataFrame:
    return _load("dim_hcpcs")


def load_dim_geography() -> pd.DataFrame:
    return _load("dim_geography")


def load_hero_geo_arbitrage() -> pd.DataFrame:
    return _load("gold_hero_geo_arbitrage")


def load_hero_non_par_premium() -> pd.DataFrame:
    return _load("gold_hero_non_par_premium")


def load_hero_jcode_concentration() -> pd.DataFrame:
    return _load("gold_hero_jcode_concentration")


def load_hero_credentials_markup() -> pd.DataFrame:
    return _load("gold_hero_credentials_markup")


def load_hero_site_neutral() -> pd.DataFrame:
    return _load("gold_hero_site_neutral")


def load_ref_basket() -> pd.DataFrame:
    return _load("ref_basket")


def load_trend_yearly() -> pd.DataFrame:
    """One row per loaded year, oldest first."""
    df = _load("gold_trend_yearly", every_year=True)
    return df if df.empty else df.sort_values("source_year")


def load_ingestion_log() -> pd.DataFrame:
    """Every CMS release loaded into Bronze."""
    return _load("ingestion_log", container="ops")


def load_fact_arrow(columns: list[str] | None):
    """One year of the fact table as pyarrow. About 10M rows: far lighter than pandas."""
    table = _table("fact_provider_service")
    return table.to_pyarrow_table(partitions=_year_filter(table), columns=columns)
