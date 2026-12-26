"""Every Bronze -> Silver -> Gold transformation, as plain DataFrame functions.

No I/O and no session setup, so the notebooks, the tests and CI all run this same code.
The notebooks read a table, call one function, and write the result.
"""

from __future__ import annotations

from pyspark.sql import Column, DataFrame, Window, functions as F
from pyspark.sql.types import DecimalType

from .columns import COLUMNS
from .credentials import provider_tier
from .schemas import SILVER_CASTS

MONEY = DecimalType(18, 2)
RATIO = DecimalType(12, 6)

BASKET_SIZE = 50
MIN_SITE_SERVICES = 1000      # hero 5: services needed in BOTH settings
MAX_UNIT_GAP = 5              # hero 5: largest gap in units billed per patient per day
MIN_MARKUP_SERVICES = 25      # hero 4: services a row needs to count
DRUG_DEPENDENT_SHARE = 0.60
# Office and outpatient visits, new and established. 99201 was retired for 2021, so leaving it
# out keeps the 2020 figure comparable with later years.
OFFICE_VISITS = ["99202", "99203", "99204", "99205", "99211", "99212", "99213", "99214", "99215"]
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
        F.when(F.trim(F.col(name)) != "", F.trim(F.col(name)))
         .cast(SILVER_CASTS.get(name, "string")).alias(name)
        for name in COLUMNS["provider_service"]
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

def build_provider_year(silver: DataFrame) -> DataFrame:
    """One row per NPI per year: the attributes CMS published that year, and its totals.

    CMS sets the participation flag per provider x procedure x setting, so an NPI can
    hold both values. It is summarised as always / mixed / never, not collapsed to a flag.
    """
    par = F.col("Is_Participating").cast("int")
    return (
        silver.groupBy(F.col("Source_Year").alias("source_year"),
                       F.col("Rndrng_NPI").alias("npi")).agg(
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


# A change in any of these starts a new version of a provider. Names, city spelling and the
# RUCA code follow the version's latest year instead.
TRACKED = ["specialty", "provider_tier", "state_abrvtn", "zip5", "credential_key"]


def build_dim_provider(provider_year: DataFrame) -> DataFrame:
    """Slowly changing dimension, type 2: one row per NPI per stretch of unchanged attributes.

    Rebuilt whole from provider_year instead of merged year by year. CMS republishes old
    years, and a merge applied out of order would leave versions that overlap.

    A year with no rows does not end a version: CMS drops any provider whose services each
    reached fewer than 11 patients, so absence means suppressed as often as it means gone.
    `n_years_observed` against the length of the range shows how much was seen.
    """
    attributes = [*PROVIDER_ATTRIBUTES, "is_org", "is_rural", "display_name"]
    by_npi = Window.partitionBy("npi").orderBy("source_year")
    state = F.struct(*TRACKED)
    versions = (
        # "MD", "M.D." and "m.d." are one credential, not three.
        provider_year.withColumn("credential_key", F.regexp_replace(
                F.upper(F.coalesce("credentials_raw", F.lit(""))), "[^A-Z]", ""))
        .withColumn("changed", F.when(F.row_number().over(by_npi) == 1, 1)
                                .when(state.eqNullSafe(F.lag(state).over(by_npi)), 0)
                                .otherwise(1))
        .withColumn("version", F.sum("changed").over(by_npi))
        .groupBy("npi", "version").agg(
            F.max_by(F.struct(*attributes), "source_year").alias("latest"),
            F.min("source_year").alias("valid_from_year"),
            F.count("*").alias("n_years_observed"),
        )
    )
    next_from = F.lead("valid_from_year").over(Window.partitionBy("npi").orderBy("version"))
    return (versions.withColumns({"valid_to_year": next_from - 1,
                                  "is_current": next_from.isNull()})
                    .select("npi", "version", "valid_from_year", "valid_to_year", "is_current",
                            "n_years_observed", "latest.*"))


def as_of(dim_provider: DataFrame, year: int) -> DataFrame:
    """The version of each provider in force in `year`. One row per NPI."""
    return dim_provider.filter(
        (F.col("valid_from_year") <= year)
        & (F.col("valid_to_year").isNull() | (F.col("valid_to_year") >= year)))


def build_dim_hcpcs(silver: DataFrame) -> DataFrame:
    """One row per HCPCS code per year. A yearly snapshot, because CMS rewords and
    reassigns codes. Keeps the long descriptions out of the fact."""
    return silver.groupBy(F.col("Source_Year").alias("source_year"),
                          F.col("HCPCS_Cd").alias("hcpcs_cd")).agg(
        F.min("HCPCS_Desc").alias("hcpcs_desc"),
        F.max("Is_Drug").alias("is_drug"),
        F.sum("Tot_Srvcs").alias("national_services"),
        _money_sum("Tot_Mdcr_Pymt_Amt").alias("national_mdcr_pymt"),
        F.countDistinct("Rndrng_NPI").alias("n_providers"),
    ).withColumn("hcpcs_family", F.substring("hcpcs_cd", 1, 1))


def build_dim_geography(silver: DataFrame) -> DataFrame:
    """One row per state, territory or military mail code, per year."""
    return silver.groupBy(F.col("Source_Year").alias("source_year"),
                          F.col("Rndrng_Prvdr_State_Abrvtn").alias("state_abrvtn")).agg(
        F.min("Rndrng_Prvdr_State_FIPS").alias("state_fips"),
        F.countDistinct("Rndrng_NPI").alias("n_providers"),
        F.sum("Tot_Benes").alias("total_benes_proxy"),
        _money_sum("Tot_Mdcr_Pymt_Amt").alias("total_mdcr_pymt"),
        F.avg(F.when(F.col("Is_Rural"), 1).otherwise(0)).alias("rural_share_of_rows"),
        F.avg("Geo_Adj_Factor").alias("avg_geo_adj_factor"),
    )


FACT_KEY = ["source_year", "npi", "hcpcs_cd", "place_of_srvc"]


def build_fact(silver: DataFrame) -> DataFrame:
    """One row per year x npi x hcpcs_cd x place_of_srvc. No surrogate key: nothing joins
    on one. Join dim_provider on npi with source_year inside its valid range."""
    return silver.select(
        F.col("Source_Year").alias("source_year"),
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


# ── Gold: hero marts, each with one set of rows per source_year ─────────────

def build_basket(fact: DataFrame, base_year: int, n: int = BASKET_SIZE) -> DataFrame:
    """The n highest-volume codes of one base year, stored once and used for every year.

    A basket that moved with the years would mix price change with change in what is
    bought. Ties break on the code, so reruns agree.
    """
    volume = (fact.filter(F.col("source_year") == base_year)
                  .groupBy("hcpcs_cd").agg(F.sum("Tot_Srvcs").alias("base_services"))
                  .orderBy(F.desc("base_services"), "hcpcs_cd").limit(n))
    order = Window.orderBy(F.desc("base_services"), "hcpcs_cd")
    return volume.withColumns({"base_year": F.lit(base_year),
                               "basket_rank": F.row_number().over(order)})


def geo_arbitrage(fact: DataFrame, basket: DataFrame) -> DataFrame:
    """Hero 1, state x rurality. What Medicare paid against its standardized amount.

    The fixed basket holds service mix constant. The rate comes first because the dollar
    premium scales with how much care a state delivers.
    """
    return (
        fact.join(F.broadcast(basket.select("hcpcs_cd")), "hcpcs_cd", "left_semi")
            .filter(F.col("Avg_Mdcr_Stdzd_Amt").isNotNull())
            .groupBy("source_year", "state_abrvtn", "ruca_bucket")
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
    """Hero 2, one row per year and specialty. Share of the allowed amount Medicare did not pay.

    Compared only where the same specialty, procedure and setting has both kinds of
    record. Participating shares are weighted by NON-participating allowed dollars, so
    both sides carry the same service mix and what is left is the participation gap.
    """
    by = ["source_year", "specialty"]
    cell = [*by, "hcpcs_cd", "place_of_srvc"]
    matched = (
        fact.groupBy(*cell).pivot("is_participating", [True, False])
            .agg(F.sum("Tot_Mdcr_Alowd_Amt").alias("allowed"),
                 F.sum("Tot_Mdcr_Pymt_Amt").alias("paid"))
            .filter((F.col("true_allowed") > 0) & (F.col("false_allowed") > 0))
    )
    shares = matched.groupBy(*by).agg(
        F.count("*").alias("n_matched_cells"),
        _money_sum("false_allowed").alias("matched_allowed"),
        _money_sum(F.col("false_allowed") - F.col("false_paid")).alias("unpaid_nonpar"),
        F.sum(F.col("false_allowed").cast("double")
              * (1 - F.col("true_paid").cast("double") / F.col("true_allowed").cast("double")))
         .cast(MONEY).alias("unpaid_expected"),
    )
    cohorts = fact.groupBy(*by).agg(
        F.countDistinct(F.when(F.col("is_participating"), F.col("npi"))).alias("n_providers_par"),
        F.countDistinct(F.when(~F.col("is_participating"), F.col("npi")))
         .alias("n_providers_nonpar"),
        _money_sum(F.when(~F.col("is_participating"), F.col("Tot_Mdcr_Alowd_Amt")))
        .alias("allowed_nonpar"),
    )
    return shares.join(cohorts, by).withColumns({
        "unpaid_share_nonpar": _divide("unpaid_nonpar", "matched_allowed", RATIO),
        "unpaid_share_par":    _divide("unpaid_expected", "matched_allowed", RATIO),
    })


def drug_concentration(fact: DataFrame) -> DataFrame:
    """Hero 3, one row per year and NPI billing any drug code, with its Lorenz coordinates."""
    drug = F.col("is_drug")
    providers = (
        fact.groupBy("source_year", "npi", "specialty", "state_abrvtn")
            .agg(
                _money_sum("Tot_Mdcr_Pymt_Amt").alias("total_mdcr_pymt"),
                _money_sum(F.when(drug, F.col("Tot_Mdcr_Pymt_Amt"))).alias("drug_mdcr_pymt"),
                F.sum(F.when(drug, F.col("Tot_Srvcs"))).alias("drug_services"),
            )
            .filter(F.col("drug_mdcr_pymt") > 0)
            .withColumn("drug_share", _divide("drug_mdcr_pymt", "total_mdcr_pymt", RATIO))
            .withColumn("is_drug_dependent", F.col("drug_share") > DRUG_DEPENDENT_SHARE)
    )
    # A Lorenz curve is one ordering of everybody in the year. npi breaks ties.
    order = Window.partitionBy("source_year").orderBy("drug_mdcr_pymt", "npi")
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
    """Hero 4, one row per year and code. Submitted charge over allowed amount, by credential."""
    per_tier = (
        fact.filter(F.col("Markup_Ratio").isNotNull()
                    & (F.col("Tot_Srvcs") >= MIN_MARKUP_SERVICES))
            .groupBy("source_year", "hcpcs_cd")
            .pivot("provider_tier", list(MARKUP_TIERS))
            .agg(F.sum("Tot_Sbmtd_Chrg").alias("sbmtd"),
                 F.sum("Tot_Mdcr_Alowd_Amt").alias("alowd"),
                 F.sum("Tot_Mdcr_Pymt_Amt").alias("paid"),
                 F.sum("Tot_Srvcs").alias("svcs"))
    )
    cols = [F.col("source_year"), F.col("hcpcs_cd"),
            F.col("hcpcs_cd").isin(SHARED_E_AND_M).alias("is_shared_e_and_m")]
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
                    .join(F.broadcast(dim_hcpcs.select("source_year", "hcpcs_cd", "hcpcs_desc")),
                          ["source_year", "hcpcs_cd"], "left"))


def site_of_service(fact: DataFrame, dim_hcpcs: DataFrame) -> DataFrame:
    """Hero 5, one row per year and code billed in both settings. Average payment per service.

    Averages are compared at the cent: a smaller difference is a tie, not a finding.

    A payment per service only compares if a service is the same thing in both settings. For
    cataract surgery it is not: optometrists bill the aftercare by the day, about 16 units per
    patient per day in an office against 1.2 in a facility.
    """
    f_units, o_units = (F.col(f"{p}_svcs") / F.col(f"{p}_days") for p in "FO")
    both = (
        fact.groupBy("source_year", "hcpcs_cd").pivot("place_of_srvc", ["F", "O"])
            .agg(F.sum("Tot_Mdcr_Pymt_Amt").alias("total"), F.sum("Tot_Srvcs").alias("svcs"),
                 F.sum("Tot_Bene_Day_Srvcs").alias("days"))
            .filter((F.col("F_svcs") >= MIN_SITE_SERVICES)
                    & (F.col("O_svcs") >= MIN_SITE_SERVICES)
                    & (f_units / o_units).between(1 / MAX_UNIT_GAP, MAX_UNIT_GAP))
            .drop("F_days", "O_days")
            .withColumns({"F_pymt": _divide("F_total", "F_svcs", MONEY),
                          "O_pymt": _divide("O_total", "O_svcs", MONEY)})
    )
    return (
        both.withColumns({
                "site_ratio": _divide("F_pymt", "O_pymt", RATIO),
                "site_neutral_savings":
                    ((F.col("F_pymt") - F.col("O_pymt")) * F.col("F_svcs")).cast(MONEY),
            })
            .join(F.broadcast(dim_hcpcs.select("source_year", "hcpcs_cd", "hcpcs_desc", "is_drug")),
                  ["source_year", "hcpcs_cd"], "left")
    )


# ── Gold: national reference and trend ──────────────────────────────────────

def national_totals(raw_geography: DataFrame) -> DataFrame:
    """One row per year and drug flag, from CMS's own national file.

    That file is aggregated before small provider-level cells are suppressed, so it is both
    an outside check on the fact table and the denominator for how much of Medicare it covers.
    """
    services = F.col("Tot_Srvcs").cast(SILVER_CASTS["Tot_Srvcs"])

    def total(avg: str) -> Column:
        return F.sum(F.col(avg).cast("double") * services).cast(MONEY)

    return (
        raw_geography.filter(F.trim("Rndrng_Prvdr_Geo_Lvl") == "National")
        .groupBy("source_year", (F.trim("HCPCS_Drug_Ind") == "Y").alias("is_drug"))
        .agg(F.sum(services).alias("national_services"),
             total("Avg_Mdcr_Alowd_Amt").alias("national_allowed"),
             total("Avg_Mdcr_Pymt_Amt").alias("national_pymt"))
    )


def trend_yearly(fact: DataFrame, national: DataFrame, concentration: DataFrame) -> DataFrame:
    """One row per year: who sees office patients, drug concentration, and coverage."""
    year = "source_year"
    visit = F.col("hcpcs_cd").isin(OFFICE_VISITS) & (F.col("place_of_srvc") == "O")

    def visits_by(*tiers: str) -> Column:
        return F.sum(F.when(visit & F.col("provider_tier").isin(*tiers), F.col("Tot_Srvcs")))

    totals = fact.groupBy(year).agg(
        F.count("*").alias("n_records"),
        F.countDistinct("npi").alias("n_providers"),
        _money_sum("Tot_Mdcr_Pymt_Amt").alias("total_pymt"),
        _money_sum(F.when(F.col("is_drug"), F.col("Tot_Mdcr_Pymt_Amt"))).alias("drug_pymt"),
        F.sum(F.when(visit, F.col("Tot_Srvcs"))).alias("office_visits"),
        visits_by("Nurse Practitioner").alias("np_visits"),
        visits_by("Physician Assistant").alias("pa_visits"),
    )
    cms = national.groupBy(year).agg(
        _money_sum("national_pymt").alias("national_pymt"),
        _money_sum(F.when(F.col("is_drug"), F.col("national_pymt"))).alias("national_drug_pymt"),
    )
    # Gini from ranks: the trapezoid area under a Lorenz curve that starts at (0, 0).
    n = F.count("*")
    drugs = concentration.groupBy(year).agg(
        n.alias("n_drug_providers"),
        (1 - (2 * F.sum(F.col("cum_share_drug").cast("double")) - 1) / n).cast(RATIO)
        .alias("drug_gini"),
        (1 - F.max(F.when(F.col("cum_share_providers") <= 0.99, F.col("cum_share_drug"))))
        .cast(RATIO).alias("drug_top1_share"),
    )
    return totals.join(cms, year).join(drugs, year).withColumns({
        "np_visit_share":     _divide("np_visits", "office_visits", RATIO),
        "pa_visit_share":     _divide("pa_visits", "office_visits", RATIO),
        "coverage_pymt":      _divide("total_pymt", "national_pymt", RATIO),
        "coverage_drug_pymt": _divide("drug_pymt", "national_drug_pymt", RATIO),
    })
