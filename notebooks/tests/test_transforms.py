"""Transform rules, each pinned to a value worked out by hand from conftest.ROWS."""

from decimal import Decimal

import pytest
from pyspark.sql import functions as F

from conftest import GEO_ROWS, raw_row
from utils import transforms as T
from utils.credentials import provider_tier


def by(df, *key):
    return {tuple(r[k] for k in key) if len(key) > 1 else r[key[0]]: r for r in df.collect()}


@pytest.mark.parametrize("specialty, credential, want", [
    ("Nurse Practitioner", "APRN-CNP", "Nurse Practitioner"),
    ("Nurse Practitioner", "CRNP", "Nurse Practitioner"),
    ("Nurse Practitioner", "D.O.", "Nurse Practitioner"),
    ("Physician Assistant", None, "Physician Assistant"),
    ("Certified Registered Nurse Anesthetist (CRNA)", "APRN", "Nurse Anesthetist (CRNA)"),
    ("Neurology", "MD PHD", "Physician (MD/DO)"),
    ("Neurology", "M.D., PH.D.", "Physician (MD/DO)"),
    ("Neurology", "M D", "Physician (MD/DO)"),
    ("Neurology", "M.B.B.S.", "Physician (MD/DO)"),
    ("Podiatry", "D.P.M.", "Specialist"),
    ("Oral Surgery (Dentist only)", "DMD", "Specialist"),   # DMD must not read as MD
    ("Psychologist, Clinical", "PHD", "Other/Unknown"),
    ("Internal Medicine", None, "Other/Unknown"),
    (None, "", "Other/Unknown"),
])
def test_provider_tier(spark, specialty, credential, want):
    df = spark.createDataFrame([(specialty, credential)], "s string, c string")
    assert df.select(provider_tier(F.col("s"), F.col("c"))).first()[0] == want


def test_silver_keeps_only_us_rows_and_trims(tables):
    silver = by(tables["silver"].filter("HCPCS_Cd = '99213'"), "Rndrng_NPI")
    assert "8" not in silver
    assert silver["3"]["Rndrng_Prvdr_Crdntls"] == "M.D., Ph.D."


def test_fractional_units_survive(tables):
    row = tables["silver"].filter("Rndrng_NPI = '7'").first()
    assert row["Tot_Srvcs"] == Decimal("13642.5")
    assert row["Tot_Mdcr_Pymt_Amt"] == Decimal("10914.00")    # an integer cast gave 10913.60


def test_ruca_buckets(tables):
    got = {r["npi"]: (r["ruca_bucket"], r["is_rural"]) for r in tables["dim_provider"].collect()}
    assert got["1"] == ("Urban", False)
    assert got["5"] == ("Large rural", True)                   # RUCA "4.1"
    assert got["4"] == ("Small rural / isolated", True)


def test_participation_is_a_status_not_a_flag(tables):
    got = {r["npi"]: r["participation_status"] for r in tables["provider_year"].collect()}
    assert (got["1"], got["2"], got["7"]) == ("mixed", "always", "never")
    assert "is_participating" not in tables["provider_year"].columns


def test_provider_year_does_not_depend_on_row_order(make_raw):
    rows = [raw_row("1", cred="MD"), raw_row("1", cred="DO", code="99214", par="N")]
    a, b = (T.build_provider_year(T.to_silver(make_raw(r), 2023)).collect()
            for r in (rows, rows[::-1]))
    assert a == b


def test_organizations_use_the_organization_name(tables):
    got = {r["npi"]: r["display_name"] for r in tables["dim_provider"].collect()}
    assert got["7"] == "Doe" and got["1"] == "Sam Doe"


def test_basket_ranks_on_summed_volume_and_breaks_ties(make_raw):
    rows = [raw_row("1", code="B", svcs="60"), raw_row("2", code="B", svcs="60"),
            raw_row("1", code="A", svcs="100"), raw_row("1", code="D", svcs="50"),
            raw_row("1", code="C", svcs="50")]
    other_year = [raw_row("1", code="D", svcs="9999")]
    fact = T.build_fact(T.to_silver(make_raw(rows), 2023)
                         .unionByName(T.to_silver(make_raw(other_year), 2022)))
    basket = T.build_basket(fact, 2023, n=3).orderBy("basket_rank").collect()
    assert [r["hcpcs_cd"] for r in basket] == ["B", "A", "C"]


def test_geo_premium_rate(spark, tables):
    basket = spark.createDataFrame([("99213",)], "hcpcs_cd string")
    row = by(T.geo_arbitrage(tables["fact"], basket), "state_abrvtn", "ruca_bucket")
    ny = row["NY", "Urban"]            # paid 80,000 + 79,996 against 70,000 + 80,000
    assert ny["total_geo_premium"] == Decimal("9996.00")
    assert ny["geo_premium_rate"] == Decimal("0.066640")


def test_participation_gap_compares_like_with_like(tables):
    rows = by(T.participation_gap(tables["fact"]), "specialty")
    # Only 99214 has both kinds of record. 99213 (participating only) must not leak in.
    im = rows["Internal Medicine"]
    assert im["n_matched_cells"] == 1
    assert (im["unpaid_share_nonpar"], im["unpaid_share_par"]) == (
        Decimal("0.300000"), Decimal("0.400000"))
    assert (im["n_providers_nonpar"], im["n_providers_par"]) == (1, 3)
    assert "Clinic or Group Practice" not in rows


def test_drug_concentration(tables):
    rows = by(T.drug_concentration(tables["fact"]), "npi")
    assert set(rows) == {"2", "7"}
    assert rows["7"]["is_drug_dependent"] and not rows["2"]["is_drug_dependent"]
    assert rows["2"]["cum_share_providers"] == Decimal("0.500000")
    assert rows["2"]["cum_share_drug"] == Decimal("0.002194")  # 24 / 10,938
    assert rows["7"]["cum_share_drug"] == 1


def test_credential_markup(tables):
    row = by(T.credential_markup(tables["fact"], tables["dim_hcpcs"]), "hcpcs_cd")
    visit = row["99213"]
    assert visit["is_shared_e_and_m"] and visit["hcpcs_desc"] == "Office visit"
    assert visit["Physician_MD_DO_markup"] == 2
    assert visit["Nurse_Practitioner_markup"] == Decimal("2.470588")     # 210 / 85
    assert visit["Nurse_Practitioner_allowed"] == 85
    assert "00100" not in row          # only an anesthetist billed it


def test_site_of_service_calls_a_sub_cent_gap_a_tie(tables):
    rows = by(T.site_of_service(tables["fact"], tables["dim_hcpcs"]), "hcpcs_cd")
    assert set(rows) == {"99213"}      # 99214 has no facility side
    assert rows["99213"]["F_pymt"] == rows["99213"]["O_pymt"] == Decimal("80.00")
    assert rows["99213"]["site_neutral_savings"] == 0


def test_site_of_service_drops_a_code_billed_in_different_units(tables):
    # Cataract aftercare: one office visit billed as many daily units, one facility operation.
    office = F.when(F.col("place_of_srvc") == "O", F.col("Tot_Srvcs") / 6).otherwise(F.col("Tot_Srvcs"))
    fact = tables["fact"].withColumn("Tot_Bene_Day_Srvcs", office)
    assert T.site_of_service(fact, tables["dim_hcpcs"]).count() == 0


# ── Provider history ────────────────────────────────────────────────────────

BASE = {"specialty": "Neurology", "provider_tier": "Physician (MD/DO)", "state_abrvtn": "NY",
        "zip5": "10001", "credentials_raw": "MD", "city": "Town"}


def history(spark, *years):
    """Versions of one provider seen in `years`: (year, attribute overrides)."""
    names = [*T.PROVIDER_ATTRIBUTES, "is_org", "is_rural", "display_name"]
    types = {"ruca_int": "int", "is_org": "boolean", "is_rural": "boolean"}
    schema = "npi string, source_year int, " + ", ".join(
        f"{n} {types.get(n, 'string')}" for n in names)
    rows = [("1", year, *[{**BASE, **change}.get(n) for n in names]) for year, change in years]
    dim = T.build_dim_provider(spark.createDataFrame(rows, schema))
    return [(r["valid_from_year"], r["valid_to_year"], r["is_current"], r["state_abrvtn"])
            for r in dim.orderBy("version").collect()]


def test_unchanged_provider_has_one_open_version(spark):
    assert history(spark, (2020, {}), (2021, {}), (2022, {})) == [(2020, None, True, "NY")]


def test_a_move_closes_one_version_and_opens_the_next(spark):
    assert history(spark, (2020, {}), (2021, {"state_abrvtn": "FL"})) == [
        (2020, 2020, False, "NY"), (2021, None, True, "FL")]


def test_moving_back_is_a_third_version(spark):
    fl = {"state_abrvtn": "FL"}
    assert [v[3] for v in history(spark, (2020, {}), (2021, fl), (2022, {}))] == ["NY", "FL", "NY"]


def test_a_missing_year_does_not_end_a_version(spark):
    assert history(spark, (2020, {}), (2023, {})) == [(2020, None, True, "NY")]
    # Seen in NY in 2020 and in FL in 2023: NY holds until there is evidence otherwise.
    assert history(spark, (2020, {}), (2023, {"state_abrvtn": "FL"}))[0][:2] == (2020, 2022)


def test_load_order_does_not_change_history(spark):
    years = [(2020, {}), (2021, {"state_abrvtn": "FL"}), (2022, {"state_abrvtn": "FL"})]
    assert history(spark, *years) == history(spark, *years[::-1])


def test_punctuation_and_city_spelling_are_not_changes(spark):
    assert len(history(spark, (2020, {}), (2021, {"credentials_raw": "M.D."}),
                       (2022, {"city": "TOWN"}))) == 1


def test_a_missing_credential_is_compared_not_ignored(spark):
    none = {"credentials_raw": None, "zip5": None}
    assert len(history(spark, (2020, none), (2021, none))) == 1
    assert len(history(spark, (2020, none), (2021, {}))) == 2


def test_as_of_returns_the_version_in_force(spark):
    dim = spark.createDataFrame(
        [("1", 2020, 2021, "NY"), ("1", 2022, None, "FL"), ("2", 2023, None, "TX")],
        "npi string, valid_from_year int, valid_to_year int, state string")
    def states(year):
        return sorted(r["state"] for r in T.as_of(dim, year).collect())
    assert [states(y) for y in (2019, 2021, 2022, 2023)] == [[], ["NY"], ["FL"], ["FL", "TX"]]


# ── National reference and trend ────────────────────────────────────────────

def test_national_totals_read_only_national_rows(make_raw):
    rows = by(T.national_totals(make_raw(GEO_ROWS, "geography_service")), "is_drug")
    assert rows[False]["national_pymt"] == 250_000        # the State row would double it
    assert rows[True]["national_pymt"] == 12_000


def test_trend_yearly(tables):
    row = T.trend_yearly(tables["fact"], tables["national"],
                         T.drug_concentration(tables["fact"])).first()
    # Office visits: 1,000 + 50 + 150 by physicians, 100 by the NP and 100 by the PA.
    assert row["office_visits"] == 1400
    assert row["np_visit_share"] == row["pa_visit_share"] == Decimal("0.071429")
    assert row["coverage_drug_pymt"] == Decimal("0.911500")       # 10,938 / 12,000
    assert row["coverage_pymt"] == Decimal("0.791733")            # 207,434 / 262,000
    # Two drug billers holding 24 and 10,914: Gini = 1/2 - 24/10,938
    assert row["drug_gini"] == Decimal("0.497806")
