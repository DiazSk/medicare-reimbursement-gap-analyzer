"""Transform rules, each pinned to a value worked out by hand from conftest.ROWS."""

from decimal import Decimal

import pytest
from pyspark.sql import functions as F

from conftest import raw_row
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
    got = {r["npi"]: r["participation_status"] for r in tables["dim_provider"].collect()}
    assert (got["1"], got["2"], got["7"]) == ("mixed", "always", "never")
    assert "is_participating" not in tables["dim_provider"].columns


def test_dim_provider_does_not_depend_on_row_order(make_raw):
    rows = [raw_row("1", cred="MD"), raw_row("1", cred="DO", code="99214", par="N")]
    a, b = (T.build_dim_provider(T.to_silver(make_raw(r), 2023)).collect()
            for r in (rows, rows[::-1]))
    assert a == b


def test_organizations_use_the_organization_name(tables):
    got = {r["npi"]: r["display_name"] for r in tables["dim_provider"].collect()}
    assert got["7"] == "Doe" and got["1"] == "Sam Doe"


def test_top_codes_ranks_on_summed_volume_and_breaks_ties(make_raw):
    rows = [raw_row("1", code="B", svcs="60"), raw_row("2", code="B", svcs="60"),
            raw_row("1", code="A", svcs="100"), raw_row("1", code="D", svcs="50"),
            raw_row("1", code="C", svcs="50")]
    assert T.top_codes(T.build_fact(T.to_silver(make_raw(rows), 2023)), 3) == ["B", "A", "C"]


def test_geo_premium_rate(tables):
    row = by(T.geo_arbitrage(tables["fact"], ["99213"]), "state_abrvtn", "ruca_bucket")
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
