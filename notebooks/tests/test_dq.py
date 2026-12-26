"""Every check passes on good data and fails on the one corruption it exists for."""

import pytest
from pyspark.sql import functions as F

from utils import dq


def set_where(table, where, col, value):
    def corrupt(t):
        new = F.lit(value).cast(t[table].schema[col].dataType)
        return {**t, table: t[table].withColumn(col, F.when(F.expr(where), new)
                                                      .otherwise(F.col(col)))}
    return corrupt


def repeat_a_row(table):
    return lambda t: {**t, table: t[table].unionByName(t[table].limit(1))}


def drop(table, where):
    return lambda t: {**t, table: t[table].filter(f"NOT ({where})")}


CORRUPTIONS = {
    "npi_not_null": set_where("silver", "Rndrng_NPI = '1'", "Rndrng_NPI", None),
    "hcpcs_not_null": set_where("silver", "Rndrng_NPI = '1'", "HCPCS_Cd", None),
    "measures_not_null": set_where("silver", "Rndrng_NPI = '1'", "Avg_Mdcr_Stdzd_Amt", None),
    "place_in_domain": set_where("silver", "Rndrng_NPI = '1'", "Place_Of_Srvc", None),
    "entity_in_domain": set_where("silver", "Rndrng_NPI = '1'", "Rndrng_Prvdr_Ent_Cd", "X"),
    "participation_in_domain":
        set_where("silver", "Rndrng_NPI = '1'", "Rndrng_Prvdr_Mdcr_Prtcptg_Ind", None),
    "beneficiaries_at_least_11": set_where("silver", "Rndrng_NPI = '1'", "Tot_Benes", 10),
    "amounts_not_negative": set_where("silver", "Rndrng_NPI = '1'", "Avg_Mdcr_Pymt_Amt", -1),
    "tier_in_domain": set_where("silver", "Rndrng_NPI = '1'", "Provider_Tier", "Doctor"),
    "tier_specialties_present":
        set_where("silver", "Rndrng_NPI = '4'", "Rndrng_Prvdr_Type", "Nurse Practitioners"),
    "provider_attributes_single_valued":
        set_where("silver", "Rndrng_NPI = '1' AND HCPCS_Cd = '99214'",
                  "Rndrng_Prvdr_Type", "Cardiology"),
    "fact_grain_unique": repeat_a_row("fact"),
    "dim_provider_unique": repeat_a_row("dim_provider"),
    "dim_hcpcs_unique": repeat_a_row("dim_hcpcs"),
    "dim_geography_unique": repeat_a_row("dim_geography"),
    "fact_provider_exists": drop("dim_provider", "npi = '1'"),
    "fact_hcpcs_exists": drop("dim_hcpcs", "hcpcs_cd = '99213'"),
    "fact_geography_exists": set_where("fact", "npi = '1'", "state_abrvtn", None),
    "rows_bronze_to_silver": drop("silver", "Rndrng_NPI = '1'"),
    "rows_silver_to_fact": repeat_a_row("fact"),
    "dollars_silver_to_fact": set_where("fact", "npi = '1'", "Tot_Mdcr_Pymt_Amt", 0),
    "provider_versions_contiguous":
        set_where("dim_provider_history", "npi = '1'", "valid_to_year", 2022),
    "dollars_fact_to_provider_year":
        set_where("provider_year", "npi = '1'", "total_mdcr_pymt", 0),
    "dollars_within_national": set_where("national", "is_drug", "national_pymt", 10937),
    "decimal_drift": set_where("silver", "Rndrng_NPI = '1'", "Tot_Mdcr_Pymt_Amt", 0),
}


def test_good_data_passes_every_check(tables):
    assert [r for r in dq.run_checks(tables) if not r.passed] == []


def test_every_check_has_a_corruption():
    assert set(CORRUPTIONS) == set(dq.CHECKS)


@pytest.mark.parametrize("name", list(dq.CHECKS))
def test_check_can_fail(tables, name):
    [result] = dq.run_checks(CORRUPTIONS[name](tables), only=[name])
    assert not result.passed
