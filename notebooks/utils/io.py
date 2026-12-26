"""Reading and writing Delta tables one source_year at a time."""

from __future__ import annotations

from pyspark.errors import AnalysisException
from pyspark.sql import DataFrame, DataFrameWriter, SparkSession, functions as F

from .paths import BRONZE, CATALOG_MODE, CSV_OPTIONS, INGESTION_LOG, LANDING
from .schemas import RAW_SCHEMAS


def read(spark: SparkSession, path: str, year: int | None = None) -> DataFrame:
    df = spark.read.table(path) if CATALOG_MODE else spark.read.format("delta").load(path)
    return df if year is None else df.filter(F.col("source_year") == year)


def exists(spark: SparkSession, path: str) -> bool:
    if CATALOG_MODE:
        return spark.catalog.tableExists(path)
    from delta.tables import DeltaTable

    return DeltaTable.isDeltaTable(spark, path)


def _save(writer: DataFrameWriter, path: str) -> None:
    if CATALOG_MODE:
        writer.saveAsTable(path)
    else:
        writer.save(path)


def cached(df: DataFrame) -> DataFrame:
    """Keep a frame in memory where that is allowed. Serverless compute refuses."""
    return df if CATALOG_MODE else df.cache()


def write_year(df: DataFrame, path: str, year: int) -> None:
    """Replace one year of a table and leave the others alone, so a rerun changes nothing.

    Delta rejects the write if any row falls outside the year, so a mislabelled frame
    fails here instead of landing in another year's partition.
    """
    _save(df.write.format("delta").mode("overwrite").partitionBy("source_year")
            .option("replaceWhere", f"source_year = {int(year)}"), path)


def write_all(df: DataFrame, path: str) -> None:
    _save(df.write.format("delta").mode("overwrite").option("overwriteSchema", "true"), path)


def append(df: DataFrame, path: str) -> None:
    _save(df.write.format("delta").mode("append"), path)


def held_release(spark: SparkSession, dataset: str, year: int):
    """The ingestion log's latest row for a dataset and year, or None."""
    if not exists(spark, INGESTION_LOG):
        return None
    return (read(spark, INGESTION_LOG, year).filter(F.col("dataset") == dataset)
            .orderBy(F.desc("loaded_at")).first())


def finished(spark: SparkSession, path: str, year: int, since) -> bool:
    """Whether the last table a run writes holds the year and was written after ``since``.

    # ponytail: the write time covers the whole table, so loading another year in between
    # hides an unfinished one. Keep a run log if years are ever loaded in parallel.
    """
    if not exists(spark, path) or read(spark, path, year).isEmpty():
        return False
    target = path if CATALOG_MODE else f"delta.`{path}`"
    return spark.sql(f"DESCRIBE DETAIL {target}").first()["lastModified"] > since


def load_release(spark: SparkSession, dataset: str, year: int) -> str:
    """Landing CSV -> Bronze for one dataset and year. Returns what happened.

    Skips a release Bronze already holds. The log row is written last, so a load that
    dies half way is not recorded and the next run repeats it.
    """
    logged = held_release(spark, dataset, year)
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
    append(spark.createDataFrame([{**entry, "source_year": year}],
                                 "dataset string, source_year int, url string, modified string, "
                                 "file string, bytes long, sha256 string, rows long")
                .withColumn("loaded_at", F.current_timestamp()), INGESTION_LOG)
    return f"{dataset} {year}: loaded {landed:,} rows into Bronze"
