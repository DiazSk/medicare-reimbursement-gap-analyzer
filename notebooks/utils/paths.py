"""Where every table lives. One code path, three targets.

* **Local**: set ``LAKEHOUSE_LOCAL_ROOT`` to a folder and every table is a path under it.
* **Azure**: set ``AZURE_STORAGE_ACCOUNT`` and every table is an ``abfss://`` path in ADLS
  Gen2, where the project was first built. That subscription is retired.
* **Databricks (neither set)**: every table is a Unity Catalog table, named without a schema.
  ``session.connect`` selects the schema, so one job can run against dev or production.

``landing`` holds the CMS files exactly as downloaded by pipeline/ingest.py, one folder per
dataset and year. Everything after it is Delta.
"""

import os

STORAGE_ACCOUNT = "sthealthcareplatdev"

# Resolved once at import. Every notebook imports this package before it builds a
# SparkSession, so the runner has already set the environment by this point.
_LOCAL_ROOT = (os.getenv("LAKEHOUSE_LOCAL_ROOT") or "").rstrip("/")
LOCAL_MODE = bool(_LOCAL_ROOT)
CATALOG_MODE = not LOCAL_MODE and not os.getenv("AZURE_STORAGE_ACCOUNT")


def abfss(container: str, suffix: str) -> str:
    """The table ``suffix`` of one layer: a path, or a table name in catalog mode."""
    if CATALOG_MODE:
        name = suffix.rstrip("/")
        return name if name.startswith(f"{container}_") else f"{container}_{name}"
    if LOCAL_MODE:
        return f"{_LOCAL_ROOT}/{container}/{suffix}"
    return f"abfss://{container}@{STORAGE_ACCOUNT}.dfs.core.windows.net/{suffix}"


CSV_OPTIONS = {
    "header": "true",
    # RFC 4180 escapes a quote by doubling it; Spark's default escape is a backslash.
    "escape": '"',
    # The default maps columns by position and ignores the header. False compares names
    # with the schema and fails if CMS ever reorders the file.
    "enforceSchema": "false",
    # Not multiLine: that makes a 3 GB file unsplittable. ingest.py's row count would
    # already have failed on a line break inside a field.
}


def LANDING(dataset: str, year: int) -> str:
    if CATALOG_MODE:      # files cannot be a table; they sit in the schema's landing volume
        schema = os.environ["LAKEHOUSE_SCHEMA"].replace(".", "/")
        return f"/Volumes/{schema}/landing/{dataset}/{year}"
    return abfss("landing", f"{dataset}/{year}")


def BRONZE(dataset: str) -> str:
    return abfss("bronze", f"{dataset}/")


def GOLD(name: str) -> str:
    return abfss("gold", f"{name}/")


SILVER_PHYSICIAN = abfss("silver", "physician_by_provider_service/")
INGESTION_LOG = abfss("ops", "ingestion_log/")
DQ_RESULTS = abfss("ops", "dq_results/")
