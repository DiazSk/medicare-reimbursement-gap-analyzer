"""Where every table lives. One code path, two roots.

* **Local**: set ``LAKEHOUSE_LOCAL_ROOT`` to a folder and everything resolves under it.
* **Azure (default)**: ``abfss://`` URIs into the ADLS Gen2 containers the project was
  first built on. That subscription is retired; the paths are kept so the notebooks still
  describe a cloud deployment.

``landing`` holds the CMS files exactly as downloaded by pipeline/ingest.py, one folder per
dataset and year. Everything after it is Delta.
"""

import os

STORAGE_ACCOUNT = "sthealthcareplatdev"

# Resolved once at import. Every notebook imports this package before it builds a
# SparkSession, so the runner has already set the environment by this point.
_LOCAL_ROOT = (os.getenv("LAKEHOUSE_LOCAL_ROOT") or "").rstrip("/")
LOCAL_MODE = bool(_LOCAL_ROOT)


def abfss(container: str, suffix: str) -> str:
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
    return abfss("landing", f"{dataset}/{year}")


def BRONZE(dataset: str) -> str:
    return abfss("bronze", f"{dataset}/")


def GOLD(name: str) -> str:
    return abfss("gold", f"{name}/")


SILVER_PHYSICIAN = abfss("silver", "physician_by_provider_service/")
INGESTION_LOG = abfss("ops", "ingestion_log/")
DQ_RESULTS = abfss("ops", "dq_results/")
