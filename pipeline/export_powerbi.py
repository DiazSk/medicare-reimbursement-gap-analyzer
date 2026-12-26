#!/usr/bin/env python
"""Export the Gold layer to Parquet for Power BI Desktop (Import mode).

Power BI Desktop cannot read Delta without a connector, but it reads Parquet
natively via Get Data > Parquet. This flattens each Gold Delta table into one
Parquet file. DECIMAL becomes float64, because Power BI's Parquet reader handles
high-precision decimals inconsistently.

Exports the latest loaded year of each table, plus the trend for every year. Output goes to
powerbi/data/, which is gitignored: fact_provider_service alone is close to 10M rows.

Usage:  python pipeline/export_powerbi.py
"""

import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
os.environ["DATA_LOADER_STRICT"] = "1"
sys.path.insert(0, str(REPO / "dashboard"))

import pandas as pd  # noqa: E402

from utils import data_loader as dl  # noqa: E402

OUT = REPO / "powerbi" / "data"
TABLES = {
    "dim_provider": lambda: as_of(dl.load_dim_provider(), dl.data_year()),
    "provider_year": dl.load_provider_year,
    "dim_hcpcs": dl.load_dim_hcpcs,
    "dim_geography": dl.load_dim_geography,
    "fact_provider_service": lambda: dl.floats(dl.load_fact_arrow(None)).to_pandas(),
    "gold_hero_geo_arbitrage": dl.load_hero_geo_arbitrage,
    "gold_hero_non_par_premium": dl.load_hero_non_par_premium,
    "gold_hero_jcode_concentration": dl.load_hero_jcode_concentration,
    "gold_hero_credentials_markup": dl.load_hero_credentials_markup,
    "gold_hero_site_neutral": dl.load_hero_site_neutral,
    "gold_trend_yearly": dl.load_trend_yearly,
}


def as_of(history: pd.DataFrame, year: int) -> pd.DataFrame:
    """The provider version in force that year: one row per NPI, so it can be a key."""
    return history[(history["valid_from_year"] <= year)
                   & ~(history["valid_to_year"] < year)]


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    total = 0
    for name, loader in TABLES.items():
        df = loader()
        if df.empty:
            raise SystemExit(f"FAIL: {name} is empty — run pipeline/run_local.py first.")
        path = OUT / f"{name}.parquet"
        df.to_parquet(path, index=False, compression="snappy")
        mb = path.stat().st_size / 1e6
        total += mb
        print(f"  {name:<32} {len(df):>9,} rows  {mb:>8.1f} MB")
    print(f"\nWrote {len(TABLES)} Parquet files to {OUT.relative_to(REPO)} "
          f"({total:.0f} MB total)")
    print("Next: Power BI Desktop > Get Data > Parquet, then follow powerbi/BUILD_GUIDE.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
