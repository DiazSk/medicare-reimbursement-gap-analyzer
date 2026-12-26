"""Reading and writing Delta tables one source_year at a time."""

from __future__ import annotations

from pyspark.errors import AnalysisException
from pyspark.sql import DataFrame, SparkSession, functions as F

from .paths import BRONZE, CSV_OPTIONS, INGESTION_LOG, LANDING
from .schemas import RAW_SCHEMAS


def read(spark: SparkSession, path: str, year: int | None = None) -> DataFrame:
    df = spark.read.format("delta").load(path)
    return df if year is None else df.filter(F.col("source_year") == year)


def exists(spark: SparkSession, path: str) -> bool:
    from delta.tables import DeltaTable

    return DeltaTable.isDeltaTable(spark, path)


def write_year(df: DataFrame, path: str, year: int) -> None:
    """Replace one year of a table and leave the others alone, so a rerun changes nothing.

    Delta rejects the write if any row falls outside the year, so a mislabelled frame
    fails here instead of landing in another year's partition.
    """
    (df.write.format("delta").mode("overwrite").partitionBy("source_year")
       .option("replaceWhere", f"source_year = {int(year)}").save(path))


def write_all(df: DataFrame, path: str) -> None:
    df.write.format("delta").mode("overwrite").option("overwriteSchema", "true").save(path)


def load_release(spark: SparkSession, dataset: str, year: int) -> str:
    """Landing CSV -> Bronze for one dataset and year. Returns what happened.

    Skips a release Bronze already holds. The log row is written last, so a load that
    dies half way is not recorded and the next run repeats it.
    """
    logged = None
    if exists(spark, INGESTION_LOG):
        logged = (read(spark, INGESTION_LOG, year).filter(F.col("dataset") == dataset)
                  .orderBy(F.desc("loaded_at")).first())
    folder = LANDING(dataset, year)
    try:
        release = spark.read.option("multiLine", "true").json(f"{folder}/release.json").first()
    except AnalysisException as missing:
        if logged:
            return f"{dataset} {year}: Bronze already holds {logged['rows']:,} rows"
        raise FileNotFoundError(f"No release in {folder}. Run pipeline/ingest.py {year}") from missing
    if logged and logged["sha256"] == release["sha256"]:
        return f"{dataset} {year}: Bronze already holds {logged['rows']:,} rows"

    raw = (spark.read.schema(RAW_SCHEMAS[dataset]).options(**CSV_OPTIONS)
                .csv(f"{folder}/{release['file']}"))
    write_year(raw.withColumn("source_year", F.lit(year)), BRONZE(dataset), year)
    landed = read(spark, BRONZE(dataset), year).count()
    if landed != release["rows"]:
        raise ValueError(f"{dataset} {year}: Bronze has {landed:,} rows, "
                         f"the verified file has {release['rows']:,}")
    entry = {k: release[k] for k in ("dataset", "url", "modified", "file", "bytes", "sha256", "rows")}
    (spark.createDataFrame([{**entry, "source_year": year}],
                           "dataset string, source_year int, url string, modified string, "
                           "file string, bytes long, sha256 string, rows long")
          .withColumn("loaded_at", F.current_timestamp())
          .write.format("delta").mode("append").save(INGESTION_LOG))
    return f"{dataset} {year}: loaded {landed:,} rows into Bronze"
