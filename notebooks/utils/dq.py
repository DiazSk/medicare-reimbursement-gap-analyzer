"""Data-quality checks as data: a name and a function that counts violations.

They run on one source_year at a time. `dim_provider` is the version of each provider in
force that year; `dim_provider_history` is every version.

A check passes when it counts zero. notebooks/tests/test_dq.py corrupts a good lakehouse
once per check and proves that check notices, so none of these can pass by accident.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from pyspark.sql import DataFrame, Window, functions as F

from .credentials import SPECIALTY_TIERS, TIERS
from .transforms import FACT_KEY, PROVIDER_ATTRIBUTES, in_scope

Tables = Mapping[str, DataFrame]

REQUIRED_MEASURES = ["Tot_Benes", "Tot_Srvcs", "Avg_Sbmtd_Chrg", "Avg_Mdcr_Alowd_Amt",
                     "Avg_Mdcr_Pymt_Amt", "Avg_Mdcr_Stdzd_Amt"]
# Recomputing the total as a float sum must agree with the exact decimal sum. The gap is
# per-row cent rounding plus summation order; 1e-9 allows about $100 on $94B.
MAX_RELATIVE_DRIFT = 1e-9


@dataclass(frozen=True)
class Result:
    check: str
    violations: float

    @property
    def passed(self) -> bool:
        return self.violations == 0


def _count(df: DataFrame, bad) -> int:
    return df.filter(bad).count()


def _duplicates(df: DataFrame, key: list[str]) -> int:
    return df.groupBy(*key).count().filter("count > 1").count()


def _orphans(child: DataFrame, parent: DataFrame, key: str) -> int:
    # Null-safe on purpose: a NULL key matches nothing and must count as an orphan.
    return child.select(key).distinct().join(parent.select(key), key, "left_anti").count()


def _dollars(df: DataFrame, col: str):
    return df.agg(F.coalesce(F.sum(col), F.lit(0)).alias("s")).first()["s"]


def _dollar_gap(a: DataFrame, col_a: str, b: DataFrame, col_b: str) -> float:
    return float(abs(_dollars(a, col_a) - _dollars(b, col_b)))


def _drift(t: Tables) -> float:
    row = t["silver"].agg(
        F.sum(F.col("Avg_Mdcr_Pymt_Amt") * F.col("Tot_Srvcs")).alias("recomputed"),
        F.sum("Tot_Mdcr_Pymt_Amt").alias("stored"),
    ).first()
    stored = float(row["stored"] or 0)
    drift = abs(float(row["recomputed"] or 0) - stored) / stored if stored else 1.0
    return 0.0 if drift < MAX_RELATIVE_DRIFT else drift


def _multi_valued_attributes(t: Tables) -> int:
    """NPIs holding two values of something dim_provider stores once."""
    differs = F.lit(False)
    for col in PROVIDER_ATTRIBUTES.values():
        differs = differs | F.coalesce(F.min(col) != F.max(col), F.lit(False))
    return t["silver"].groupBy("Rndrng_NPI").agg(differs.alias("bad")).filter("bad").count()


def _broken_versions(t: Tables) -> int:
    """Provider versions that overlap, leave a gap, run backwards or mislabel the current one."""
    following = F.lead("valid_from_year").over(
        Window.partitionBy("npi").orderBy("valid_from_year", "version"))
    good = (
        (F.col("is_current") == following.isNull())
        & F.col("valid_to_year").eqNullSafe(following - 1)
        & (F.coalesce("valid_to_year", "valid_from_year") >= F.col("valid_from_year"))
    )
    return _count(t["dim_provider_history"].withColumn("good", good), ~F.col("good"))


def _above_national(t: Tables) -> int:
    """Drug / non-drug halves where we hold more dollars than CMS paid nationally."""
    held = t["fact"].groupBy("is_drug").agg(F.sum("Tot_Mdcr_Pymt_Amt").alias("held"))
    return _count(held.join(t["national"], "is_drug", "left"),
                  ~F.coalesce(F.col("held") <= F.col("national_pymt"), F.lit(False)))


CHECKS: dict[str, Callable[[Tables], float]] = {
    # Silver: values are present and in their documented domain
    "npi_not_null": lambda t: _count(t["silver"], F.col("Rndrng_NPI").isNull()),
    "hcpcs_not_null": lambda t: _count(t["silver"], F.col("HCPCS_Cd").isNull()),
    "measures_not_null": lambda t: _count(
        t["silver"], F.greatest(*[F.col(c).isNull() for c in REQUIRED_MEASURES])),
    "place_in_domain": lambda t: _count(
        t["silver"], ~F.coalesce(F.col("Place_Of_Srvc").isin("F", "O"), F.lit(False))),
    "entity_in_domain": lambda t: _count(
        t["silver"], ~F.coalesce(F.col("Rndrng_Prvdr_Ent_Cd").isin("I", "O"), F.lit(False))),
    "participation_in_domain": lambda t: _count(
        t["silver"],
        ~F.coalesce(F.col("Rndrng_Prvdr_Mdcr_Prtcptg_Ind").isin("Y", "N"), F.lit(False))),
    "beneficiaries_at_least_11": lambda t: _count(t["silver"], F.col("Tot_Benes") < 11),
    "amounts_not_negative": lambda t: _count(
        t["silver"], F.least(*[F.col(c) for c in REQUIRED_MEASURES]) < 0),
    "tier_in_domain": lambda t: _count(
        t["silver"], ~F.coalesce(F.col("Provider_Tier").isin(*TIERS), F.lit(False))),
    # The tier rule matches these names exactly, so a CMS rename would empty a tier.
    "tier_specialties_present": lambda t: len(SPECIALTY_TIERS) - (
        t["silver"].select("Rndrng_Prvdr_Type").distinct()
        .filter(F.col("Rndrng_Prvdr_Type").isin(*SPECIALTY_TIERS)).count()),
    "provider_attributes_single_valued": _multi_valued_attributes,
    # Gold: keys are unique and every fact row finds its dimensions
    "fact_grain_unique": lambda t: _duplicates(t["fact"], FACT_KEY),
    "dim_provider_unique": lambda t: _duplicates(t["dim_provider"], ["npi"]),
    "provider_versions_contiguous": _broken_versions,
    "dim_hcpcs_unique": lambda t: _duplicates(t["dim_hcpcs"], ["hcpcs_cd"]),
    "dim_geography_unique": lambda t: _duplicates(t["dim_geography"], ["state_abrvtn"]),
    "fact_provider_exists": lambda t: _orphans(t["fact"], t["dim_provider"], "npi"),
    "fact_hcpcs_exists": lambda t: _orphans(t["fact"], t["dim_hcpcs"], "hcpcs_cd"),
    "fact_geography_exists": lambda t: _orphans(t["fact"], t["dim_geography"], "state_abrvtn"),
    # Reconciliation: nothing is lost or invented between layers
    "rows_bronze_to_silver": lambda t: abs(in_scope(t["bronze"]).count() - t["silver"].count()),
    "rows_silver_to_fact": lambda t: abs(t["silver"].count() - t["fact"].count()),
    "dollars_silver_to_fact": lambda t: _dollar_gap(
        t["silver"], "Tot_Mdcr_Pymt_Amt", t["fact"], "Tot_Mdcr_Pymt_Amt"),
    "dollars_fact_to_provider_year": lambda t: _dollar_gap(
        t["fact"], "Tot_Mdcr_Pymt_Amt", t["provider_year"], "total_mdcr_pymt"),
    "dollars_within_national": _above_national,
    "decimal_drift": _drift,
}


def run_checks(tables: Tables, only=None) -> list[Result]:
    return [Result(n, CHECKS[n](tables)) for n in (only or CHECKS)]
