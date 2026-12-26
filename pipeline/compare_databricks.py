#!/usr/bin/env python
"""Compare one year on Databricks with the local build: row counts and every numeric column's sum.

Usage:  python pipeline/compare_databricks.py 2024 [catalog.schema]

Needs `databricks auth login` and that year loaded in both places. dim_provider is left out: it
spans every loaded year, and the two builds may hold different ones.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import duckdb
from deltalake import DeltaTable

ROOT = Path(os.getenv("LAKEHOUSE_LOCAL_ROOT")
            or Path(__file__).resolve().parent.parent / "data" / "v2")
TABLES = {
    "silver": ["physician_by_provider_service"],
    "gold": ["provider_year", "dim_hcpcs", "dim_geography", "fact_provider_service",
             "ref_national_totals", "ref_basket", "gold_hero_geo_arbitrage",
             "gold_hero_non_par_premium", "gold_hero_jcode_concentration",
             "gold_hero_credentials_markup", "gold_hero_site_neutral", "gold_trend_yearly"],
}
NUMERIC = ("DECIMAL", "BIGINT", "INTEGER", "DOUBLE")


def cli(*args: str):
    done = subprocess.run(["databricks", *args, "-o", "json"], capture_output=True, text=True)
    if done.returncode:
        raise SystemExit(done.stderr)
    return json.loads(done.stdout)


def remote_row(warehouse: str, query: str) -> list:
    body = {"warehouse_id": warehouse, "statement": query, "wait_timeout": "50s"}
    answer = cli("api", "post", "/api/2.0/sql/statements", "--json", json.dumps(body))
    if answer["status"]["state"] != "SUCCEEDED":
        raise SystemExit(f"FAIL: {answer['status']}")
    return [None if v is None else float(v) for v in answer["result"]["data_array"][0]]


def close(a, b) -> bool:
    """Equal to nine digits. Float sums depend on the order the rows are added in."""
    if a is None or b is None:
        return a is b
    return abs(a - b) <= 1e-9 * max(1, abs(b))


def main(argv: list[str]) -> int:
    if not argv or not argv[0].isdigit():
        print(__doc__)
        return 2
    year, schema = int(argv[0]), argv[1] if len(argv) > 1 else "workspace.medicare"
    warehouse = cli("warehouses", "list")[0]["id"]
    con, differ = duckdb.connect(), []
    for layer, names in TABLES.items():
        for name in names:
            con.register("t", DeltaTable(str(ROOT / layer / name)).to_pyarrow_dataset())
            types = {n: t for n, t, *_ in con.sql("DESCRIBE t").fetchall()}
            columns = [n for n, t in types.items() if t.split("(")[0] in NUMERIC]
            sums = ", ".join(f"SUM(CAST({n} AS DOUBLE))" for n in columns)
            where = f"WHERE source_year = {year}" if "source_year" in map(str.lower, types) else ""
            query = f"SELECT COUNT(*), {sums} FROM {{}} {where}"
            here = con.sql(query.format("t")).fetchone()
            table = name if name.startswith(f"{layer}_") else f"{layer}_{name}"
            there = remote_row(warehouse, query.format(f"{schema}.{table}"))
            wrong = [c for c, a, b in zip(["rows", *columns], there, here) if not close(a, b)]
            differ += [f"{table}.{c}" for c in wrong]
            print(f"  {'DIFF' if wrong else 'same'}  {table:<38} {here[0]:>10,} rows, "
                  f"{len(columns)} numeric columns {wrong or ''}")
    print(f"\nFAIL: {differ}" if differ else f"\n{schema} matches the local build for {year}.")
    return bool(differ)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
