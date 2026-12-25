"""Every Bronze -> Silver -> Gold transformation, as plain DataFrame functions.

No I/O and no session setup, so the notebooks, the tests and CI all run this same code.
The notebooks read a table, call one function, and write the result.
"""

from __future__ import annotations

from pyspark.sql import Column, DataFrame, Window, functions as F
from pyspark.sql.types import DecimalType

from .credentials import provider_tier
from .schemas import CMS_RAW_SCHEMA, SILVER_CASTS

MONEY = DecimalType(18, 2)
RATIO = DecimalType(12, 6)

BASKET_SIZE = 50
MIN_SITE_SERVICES = 1000      # hero 5: services needed in BOTH settings
MIN_MARKUP_SERVICES = 25      # hero 4: services a row needs to count
DRUG_DEPENDENT_SHARE = 0.60
SHARED_E_AND_M = ["99213", "99214", "99203", "99204", "99212", "99215"]
MARKUP_TIERS = {
    "Physician (MD/DO)": "Physician_MD_DO",
    "Nurse Practitioner": "Nurse_Practitioner",
    "Physician Assistant": "Physician_Assistant",
    "Specialist": "Specialist",
}

# Provider attributes CMS publishes once per NPI per year. dq.py proves they are
# single-valued; min() below is then exact, and deterministic even if they ever are not.
PROVIDER_ATTRIBUTES = {
    "last_org_name":   "Rndrng_Prvdr_Last_Org_Name",
    "first_name":      "Rndrng_Prvdr_First_Name",
    "credentials_raw": "Rndrng_Prvdr_Crdntls",
    "provider_tier":   "Provider_Tier",
    "ent_cd":          "Rndrng_Prvdr_Ent_Cd",
    "specialty":       "Rndrng_Prvdr_Type",
    "city":            "Rndrng_Prvdr_City",
    "state_abrvtn":    "Rndrng_Prvdr_State_Abrvtn",
    "state_fips":      "Rndrng_Prvdr_State_FIPS",
    "zip5":            "Rndrng_Prvdr_Zip5",
    "ruca_int":        "RUCA_Int",
    "ruca_bucket":     "RUCA_Bucket",
}


def _money_sum(col: str | Column) -> Column:
    return F.sum(col).cast(MONEY)


def _divide(num: str, den: str, as_type: DecimalType) -> Column:
    """num / den as a double, rounded once at the end. NULL when den is not positive."""
    return F.when(
        F.col(den) > 0, (F.col(num).cast("double") / F.col(den).cast("double")).cast(as_type)
    )


# ── Silver ──────────────────────────────────────────────────────────────────

def in_scope(raw: DataFrame) -> DataFrame:
    """US providers only. The one row filter between Bronze and Silver."""
    return raw.filter(F.trim(F.col("Rndrng_Prvdr_Cntry")) == "US")


def to_silver(raw: DataFrame, source_year: int) -> DataFrame:
    """Trim, cast and enrich the 28 raw string columns. One row in, one row out."""
    trimmed = in_scope(raw).select(*[
        F.when(F.trim(F.col(f.name)) != "", F.trim(F.col(f.name)))
         .cast(SILVER_CASTS.get(f.name, "string")).alias(f.name)
        for f in CMS_RAW_SCHEMA.fields
    ])

    def total(avg: str) -> Column:
        return (F.col(avg) * F.col("Tot_Srvcs")).cast(MONEY)

    ruca = F.col("RUCA_Int")
    return (
        trimmed
        .withColumns({
            "Tot_Sbmtd_Chrg":     total("Avg_Sbmtd_Chrg"),
            "Tot_Mdcr_Alowd_Amt": total("Avg_Mdcr_Alowd_Amt"),
            "Tot_Mdcr_Pymt_Amt":  total("Avg_Mdcr_Pymt_Amt"),
            "Tot_Mdcr_Stdzd_Amt": total("Avg_Mdcr_Stdzd_Amt"),
            "Markup_Ratio":       _divide("Avg_Sbmtd_Chrg", "Avg_Mdcr_Alowd_Amt", RATIO),
            "Mdcr_Pymt_Rate":     _divide("Avg_Mdcr_Pymt_Amt", "Avg_Mdcr_Alowd_Amt", RATIO),
            "Geo_Adj_Factor":     _divide("Avg_Mdcr_Pymt_Amt", "Avg_Mdcr_Stdzd_Amt", RATIO),
            "Is_Drug":            F.col("HCPCS_Drug_Ind") == "Y",
            "Is_Facility":        F.col("Place_Of_Srvc") == "F",
            "Is_Participating":   F.col("Rndrng_Prvdr_Mdcr_Prtcptg_Ind") == "Y",
            "Is_Org":             F.col("Rndrng_Prvdr_Ent_Cd") == "O",
            "RUCA_Int":           F.col("Rndrng_Prvdr_RUCA").cast("double").cast("int"),
            "Provider_Tier":      provider_tier(F.col("Rndrng_Prvdr_Type"),
                                                F.col("Rndrng_Prvdr_Crdntls")),
            "Source_Year":        F.lit(source_year),
            "Ingested_At":        F.current_timestamp(),
        })
        .withColumns({
            "Geo_Premium": F.col("Tot_Mdcr_Pymt_Amt") - F.col("Tot_Mdcr_Stdzd_Amt"),
            "Is_Rural":    ruca.between(4, 10),
            "RUCA_Bucket": F.when(ruca.between(1, 3), "Urban")
                            .when(ruca.between(4, 6), "Large rural")
                            .when(ruca.between(7, 10), "Small rural / isolated")
                            .otherwise("Unknown"),
        })
    )


# ── Gold: star schema ───────────────────────────────────────────────────────

def build_dim_provider(silver: DataFrame) -> DataFrame:
    """One row per NPI.

    CMS sets the participation flag per provider x procedure x setting, so an NPI can
    hold both values. It is summarised as always / mixed / never, not collapsed to a flag.
    """
    par = F.col("Is_Participating").cast("int")
    return (
        silver.groupBy(F.col("Rndrng_NPI").alias("npi")).agg(
            *[F.min(src).alias(name) for name, src in PROVIDER_ATTRIBUTES.items()],
            F.when(F.min(par) == 1, "always").when(F.max(par) == 0, "never")
             .when(F.max(par) > F.min(par), "mixed").alias("participation_status"),
            _money_sum("Tot_Mdcr_Pymt_Amt").alias("total_mdcr_pymt"),
            F.sum("Tot_Srvcs").alias("total_services"),
            F.countDistinct("HCPCS_Cd").alias("n_distinct_hcpcs"),
        )
        .withColumns({
            "is_org":   F.col("ent_cd") == "O",
            "is_rural": F.col("ruca_int").between(4, 10),
        })
        .withColumn("display_name", F.when(F.col("is_org"), F.col("last_org_name"))
                    .otherwise(F.concat_ws(" ", "first_name", "last_org_name")))
    )


def build_dim_hcpcs(silver: DataFrame) -> DataFrame:
    """One row per HCPCS code. Keeps the long descriptions out of the fact."""
    return silver.groupBy(F.col("HCPCS_Cd").alias("hcpcs_cd")).agg(
        F.min("HCPCS_Desc").alias("hcpcs_desc"),
        F.max("Is_Drug").alias("is_drug"),
        F.sum("Tot_Srvcs").alias("national_services"),
        _money_sum("Tot_Mdcr_Pymt_Amt").alias("national_mdcr_pymt"),
        F.countDistinct("Rndrng_NPI").alias("n_providers"),
    ).withColumn("hcpcs_family", F.substring("hcpcs_cd", 1, 1))


def build_dim_geography(silver: DataFrame) -> DataFrame:
    """One row per state, territory or military mail code."""
    return silver.groupBy(F.col("Rndrng_Prvdr_State_Abrvtn").alias("state_abrvtn")).agg(
        F.min("Rndrng_Prvdr_State_FIPS").alias("state_fips"),
        F.countDistinct("Rndrng_NPI").alias("n_providers"),
        F.sum("Tot_Benes").alias("total_benes_proxy"),
        _money_sum("Tot_Mdcr_Pymt_Amt").alias("total_mdcr_pymt"),
        F.avg(F.when(F.col("Is_Rural"), 1).otherwise(0)).alias("rural_share_of_rows"),
        F.avg("Geo_Adj_Factor").alias("avg_geo_adj_factor"),
    )


FACT_KEY = ["npi", "hcpcs_cd", "place_of_srvc"]


def build_fact(silver: DataFrame) -> DataFrame:
    """One row per npi x hcpcs_cd x place_of_srvc. No surrogate key: nothing joins on it."""
    return silver.select(
        F.col("Rndrng_NPI").alias("npi"),
        F.col("HCPCS_Cd").alias("hcpcs_cd"),
        F.col("Place_Of_Srvc").alias("place_of_srvc"),
        F.col("Rndrng_Prvdr_Type").alias("specialty"),
        F.col("Provider_Tier").alias("provider_tier"),
        F.col("Rndrng_Prvdr_State_Abrvtn").alias("state_abrvtn"),
        F.col("RUCA_Int").alias("ruca_int"),
        F.col("RUCA_Bucket").alias("ruca_bucket"),
        F.col("Is_Rural").alias("is_rural"),
        F.col("Is_Participating").alias("is_participating"),
        F.col("Is_Org").alias("is_org"),
        F.col("Is_Drug").alias("is_drug"),
        F.col("Is_Facility").alias("is_facility"),
        "Tot_Benes", "Tot_Srvcs", "Tot_Bene_Day_Srvcs",
        "Avg_Sbmtd_Chrg", "Avg_Mdcr_Alowd_Amt", "Avg_Mdcr_Pymt_Amt", "Avg_Mdcr_Stdzd_Amt",
        "Tot_Sbmtd_Chrg", "Tot_Mdcr_Alowd_Amt", "Tot_Mdcr_Pymt_Amt", "Tot_Mdcr_Stdzd_Amt",
        "Markup_Ratio", "Mdcr_Pymt_Rate", "Geo_Adj_Factor", "Geo_Premium",
    )


# ── Gold: hero marts ────────────────────────────────────────────────────────

def top_codes(fact: DataFrame, n: int = BASKET_SIZE) -> list[str]:
    """The n highest-volume codes. Ties break on the code, so reruns agree."""
    ranked = (fact.groupBy("hcpcs_cd").agg(F.sum("Tot_Srvcs").alias("v"))
                  .orderBy(F.desc("v"), "hcpcs_cd").limit(n))
    return [r["hcpcs_cd"] for r in ranked.collect()]


def geo_arbitrage(fact: DataFrame, basket: list[str]) -> DataFrame:
    """Hero 1, state x rurality. What Medicare paid against its standardized amount.

    The fixed basket holds service mix constant. The rate comes first because the dollar
    premium scales with how much care a state delivers.
    """
    return (
        fact.filter(F.col("hcpcs_cd").isin(basket) & F.col("Avg_Mdcr_Stdzd_Amt").isNotNull())
            .groupBy("state_abrvtn", "ruca_bucket")
            .agg(
                _money_sum("Geo_Premium").alias("total_geo_premium"),
                _money_sum("Tot_Mdcr_Pymt_Amt").alias("total_pymt"),
                _money_sum("Tot_Mdcr_Stdzd_Amt").alias("total_stdzd"),
                F.sum("Tot_Benes").alias("total_benes_proxy"),
                F.sum("Tot_Srvcs").alias("total_services"),
            )
            .withColumns({
                "geo_premium_rate":     _divide("total_geo_premium", "total_stdzd", RATIO),
                "geo_premium_per_bene": _divide("total_geo_premium", "total_benes_proxy", MONEY),
            })
    )


def participation_gap(fact: DataFrame) -> DataFrame:
    """Hero 2, one row per specialty. Share of the allowed amount Medicare did not pay.

    Compared only where the same specialty, procedure and setting has both kinds of
    record. Participating shares are weighted by NON-participating allowed dollars, so
    both sides carry the same service mix and what is left is the participation gap.
    """
    cell = ["specialty", "hcpcs_cd", "place_of_srvc"]
    matched = (
        fact.groupBy(*cell).pivot("is_participating", [True, False])
            .agg(F.sum("Tot_Mdcr_Alowd_Amt").alias("allowed"),
                 F.sum("Tot_Mdcr_Pymt_Amt").alias("paid"))
            .filter((F.col("true_allowed") > 0) & (F.col("false_allowed") > 0))
    )
    shares = matched.groupBy("specialty").agg(
        F.count("*").alias("n_matched_cells"),
        _money_sum("false_allowed").alias("matched_allowed"),
        _money_sum(F.col("false_allowed") - F.col("false_paid")).alias("unpaid_nonpar"),
        F.sum(F.col("false_allowed").cast("double")
              * (1 - F.col("true_paid").cast("double") / F.col("true_allowed").cast("double")))
         .cast(MONEY).alias("unpaid_expected"),
    )
    cohorts = fact.groupBy("specialty").agg(
        F.countDistinct(F.when(F.col("is_participating"), F.col("npi"))).alias("n_providers_par"),
        F.countDistinct(F.when(~F.col("is_participating"), F.col("npi")))
         .alias("n_providers_nonpar"),
        _money_sum(F.when(~F.col("is_participating"), F.col("Tot_Mdcr_Alowd_Amt")))
        .alias("allowed_nonpar"),
    )
    return shares.join(cohorts, "specialty").withColumns({
        "unpaid_share_nonpar": _divide("unpaid_nonpar", "matched_allowed", RATIO),
        "unpaid_share_par":    _divide("unpaid_expected", "matched_allowed", RATIO),
    })


def drug_concentration(fact: DataFrame) -> DataFrame:
    """Hero 3, one row per NPI billing any drug code, with its Lorenz coordinates."""
    drug = F.col("is_drug")
    providers = (
        fact.groupBy("npi", "specialty", "state_abrvtn")
            .agg(
                _money_sum("Tot_Mdcr_Pymt_Amt").alias("total_mdcr_pymt"),
                _money_sum(F.when(drug, F.col("Tot_Mdcr_Pymt_Amt"))).alias("drug_mdcr_pymt"),
                F.sum(F.when(drug, F.col("Tot_Srvcs"))).alias("drug_services"),
            )
            .filter(F.col("drug_mdcr_pymt") > 0)
            .withColumn("drug_share", _divide("drug_mdcr_pymt", "total_mdcr_pymt", RATIO))
            .withColumn("is_drug_dependent", F.col("drug_share") > DRUG_DEPENDENT_SHARE)
    )
    # Unpartitioned on purpose: a Lorenz curve is one global ordering. npi breaks ties.
    # ponytail: one-partition sort of ~221k rows; partition by year when years are added.
    order = Window.orderBy("drug_mdcr_pymt", "npi")
    everyone = order.rowsBetween(Window.unboundedPreceding, Window.unboundedFollowing)
    running = order.rowsBetween(Window.unboundedPreceding, Window.currentRow)
    return providers.withColumns({
        "cum_share_providers":
            (F.row_number().over(order) / F.count("*").over(everyone)).cast(RATIO),
        "cum_share_drug":
            (F.sum("drug_mdcr_pymt").over(running).cast("double")
             / F.sum("drug_mdcr_pymt").over(everyone).cast("double")).cast(RATIO),
    })


def credential_markup(fact: DataFrame, dim_hcpcs: DataFrame) -> DataFrame:
    """Hero 4, one row per code. Submitted charge over allowed amount, by credential."""
    per_tier = (
        fact.filter(F.col("Markup_Ratio").isNotNull()
                    & (F.col("Tot_Srvcs") >= MIN_MARKUP_SERVICES))
            .groupBy("hcpcs_cd")
            .pivot("provider_tier", list(MARKUP_TIERS))
            .agg(F.sum("Tot_Sbmtd_Chrg").alias("sbmtd"),
                 F.sum("Tot_Mdcr_Alowd_Amt").alias("alowd"),
                 F.sum("Tot_Mdcr_Pymt_Amt").alias("paid"),
                 F.sum("Tot_Srvcs").alias("svcs"))
    )
    cols = [F.col("hcpcs_cd"), F.col("hcpcs_cd").isin(SHARED_E_AND_M).alias("is_shared_e_and_m")]
    any_tier = F.lit(False)
    for tier, name in MARKUP_TIERS.items():
        svcs = F.col(f"`{tier}_svcs`")
        cols += [
            _divide(f"`{tier}_sbmtd`", f"`{tier}_alowd`", RATIO).alias(f"{name}_markup"),
            _divide(f"`{tier}_sbmtd`", f"`{tier}_svcs`", MONEY).alias(f"{name}_charge"),
            _divide(f"`{tier}_alowd`", f"`{tier}_svcs`", MONEY).alias(f"{name}_allowed"),
            _divide(f"`{tier}_paid`", f"`{tier}_svcs`", MONEY).alias(f"{name}_pymt"),
            svcs.alias(f"{name}_svcs"),
        ]
        any_tier = any_tier | svcs.isNotNull()
    return (per_tier.filter(any_tier).select(*cols)
                    .join(F.broadcast(dim_hcpcs.select("hcpcs_cd", "hcpcs_desc")),
                          "hcpcs_cd", "left"))


def site_of_service(fact: DataFrame, dim_hcpcs: DataFrame) -> DataFrame:
    """Hero 5, one row per code billed in both settings. Average payment per service.

    Averages are compared at the cent: a smaller difference is a tie, not a finding.
    """
    both = (
        fact.groupBy("hcpcs_cd").pivot("place_of_srvc", ["F", "O"])
            .agg(F.sum("Tot_Mdcr_Pymt_Amt").alias("total"), F.sum("Tot_Srvcs").alias("svcs"))
            .filter((F.col("F_svcs") >= MIN_SITE_SERVICES)
                    & (F.col("O_svcs") >= MIN_SITE_SERVICES))
            .withColumns({"F_pymt": _divide("F_total", "F_svcs", MONEY),
                          "O_pymt": _divide("O_total", "O_svcs", MONEY)})
    )
    return (
        both.withColumns({
                "site_ratio": _divide("F_pymt", "O_pymt", RATIO),
                "site_neutral_savings":
                    ((F.col("F_pymt") - F.col("O_pymt")) * F.col("F_svcs")).cast(MONEY),
            })
            .join(F.broadcast(dim_hcpcs.select("hcpcs_cd", "hcpcs_desc", "is_drug")),
                  "hcpcs_cd", "left")
    )
