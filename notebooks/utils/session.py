"""Point the Spark session at whichever storage paths.py resolved to."""

import os
import re

from .paths import CATALOG_MODE


def connect(spark, dbutils) -> None:
    """Call once per notebook, before reading or writing any table."""
    if not CATALOG_MODE:
        from .secrets import configure_adls_oauth

        configure_adls_oauth(spark, dbutils)      # does nothing in local mode
        return
    dbutils.widgets.text("schema", "workspace.medicare")
    schema = dbutils.widgets.get("schema")
    if not re.fullmatch(r"\w+\.\w+", schema):
        raise ValueError(f"schema must look like catalog.schema, got {schema!r}")
    os.environ["LAKEHOUSE_SCHEMA"] = schema
    spark.sql(f"USE {schema}")
    print(f"Unity Catalog: {schema}")
