"""A tiny synthetic lakehouse: invented providers, one row per edge case."""

import os
import sys
import tempfile
from pathlib import Path

import pytest

NOTEBOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(NOTEBOOKS))
# Set before the first `import utils`: that import is what configures the JVM.
os.environ.setdefault("LAKEHOUSE_LOCAL_ROOT", tempfile.mkdtemp(prefix="lakehouse-test-"))

DEFAULTS = {
    "Rndrng_Prvdr_Last_Org_Name": "Doe", "Rndrng_Prvdr_First_Name": "Sam",
    "Rndrng_Prvdr_Crdntls": "MD", "Rndrng_Prvdr_Ent_Cd": "I", "Rndrng_Prvdr_City": "Town",
    "Rndrng_Prvdr_State_Abrvtn": "NY", "Rndrng_Prvdr_State_FIPS": "36",
    "Rndrng_Prvdr_Zip5": "10001", "Rndrng_Prvdr_RUCA": "1", "Rndrng_Prvdr_Cntry": "US",
    "Rndrng_Prvdr_Type": "Internal Medicine", "Rndrng_Prvdr_Mdcr_Prtcptg_Ind": "Y",
    "HCPCS_Cd": "99213", "HCPCS_Desc": "Office visit", "HCPCS_Drug_Ind": "N",
    "Place_Of_Srvc": "O", "Tot_Benes": "20", "Tot_Srvcs": "100", "Tot_Bene_Day_Srvcs": "100",
    "Avg_Sbmtd_Chrg": "200", "Avg_Mdcr_Alowd_Amt": "100", "Avg_Mdcr_Pymt_Amt": "80",
    "Avg_Mdcr_Stdzd_Amt": "80",
}
SHORT = {"npi": "Rndrng_NPI", "cred": "Rndrng_Prvdr_Crdntls", "spec": "Rndrng_Prvdr_Type",
         "par": "Rndrng_Prvdr_Mdcr_Prtcptg_Ind", "code": "HCPCS_Cd", "place": "Place_Of_Srvc",
         "svcs": "Tot_Srvcs", "benes": "Tot_Benes", "charge": "Avg_Sbmtd_Chrg",
         "allowed": "Avg_Mdcr_Alowd_Amt", "paid": "Avg_Mdcr_Pymt_Amt",
         "std": "Avg_Mdcr_Stdzd_Amt", "drug": "HCPCS_Drug_Ind", "ent": "Rndrng_Prvdr_Ent_Cd",
         "state": "Rndrng_Prvdr_State_Abrvtn", "ruca": "Rndrng_Prvdr_RUCA",
         "cntry": "Rndrng_Prvdr_Cntry"}


def raw_row(npi, **over):
    row = {**DEFAULTS, "Rndrng_NPI": npi}
    row.update({SHORT[k]: v for k, v in over.items()})
    return row


ROWS = [
    # Provider 1: participating for one procedure, not for another -> "mixed"
    raw_row("1", svcs="1000", paid="80", std="70"),
    raw_row("1", code="99214", par="N", svcs="50", allowed="100", paid="70"),
    raw_row("2", code="99214", svcs="150", allowed="100", paid="60"),
    # Facility side of 99213, 0.4 cents under the office average: a tie at the cent
    raw_row("3", place="F", svcs="1000", paid="79.996", cred=" M.D., Ph.D. "),
    # Nurse practitioner whose credential no fixed list anticipates
    raw_row("4", spec="Nurse Practitioner", cred="APRN-CNP", charge="210", allowed="85",
            paid="80", state="AR", ruca="7"),
    raw_row("5", spec="Physician Assistant", cred=None, state="AR", ruca="4.1"),
    raw_row("6", spec="Certified Registered Nurse Anesthetist (CRNA)", cred="CRNA",
            code="00100", place="F"),
    # Fractional drug units, and an organization that never participates
    raw_row("7", ent="O", cred=None, spec="Clinic or Group Practice", par="N", code="J1100",
            drug="Y", svcs="13642.5", charge="2", allowed="1", paid="0.8", std="0.8"),
    raw_row("2", code="J1100", drug="Y", svcs="30", charge="2", allowed="1", paid="0.8",
            std="0.8"),
    # Dropped by the US-only filter
    raw_row("8", cntry="CA"),
]


def geo_row(level="National", code="99213", drug="N", svcs="2500", paid="100"):
    return {"Rndrng_Prvdr_Geo_Lvl": level, "HCPCS_Cd": code, "HCPCS_Drug_Ind": drug,
            "Place_Of_Srvc": "O", "Tot_Srvcs": svcs, "Avg_Mdcr_Alowd_Amt": "120",
            "Avg_Mdcr_Pymt_Amt": paid}


# ROWS hold $196,496.00 of non-drug and $10,938.00 of drug payment.
GEO_ROWS = [geo_row(), geo_row(code="J1100", drug="Y", svcs="15000", paid="0.8"),
            geo_row(level="State")]


@pytest.fixture(scope="session")
def spark():
    import utils  # noqa: F401  (sets PYSPARK_SUBMIT_ARGS)
    from pyspark.sql import SparkSession

    session = SparkSession.builder.appName("tests").getOrCreate()
    session.conf.set("spark.sql.shuffle.partitions", "2")
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


@pytest.fixture(scope="session")
def make_raw(spark):
    from pyspark.sql import functions as F

    from utils.schemas import RAW_SCHEMAS

    def make(rows, dataset="provider_service", year=2023):
        schema = RAW_SCHEMAS[dataset]
        return (spark.createDataFrame([[r.get(n) for n in schema.names] for r in rows], schema)
                     .withColumn("source_year", F.lit(year)))

    return make


@pytest.fixture(scope="session")
def tables(make_raw):
    """The fixture carried through every layer, cached so each test reuses it."""
    from utils import transforms as T

    bronze = make_raw(ROWS)
    silver = T.to_silver(bronze, 2023).cache()
    provider_year = T.build_provider_year(silver).cache()
    history = T.build_dim_provider(provider_year)
    built = {
        "bronze": bronze, "silver": silver, "fact": T.build_fact(silver),
        "provider_year": provider_year, "dim_provider_history": history,
        "dim_provider": T.as_of(history, 2023),
        "national": T.national_totals(make_raw(GEO_ROWS, "geography_service")),
        "dim_hcpcs": T.build_dim_hcpcs(silver),
        "dim_geography": T.build_dim_geography(silver),
    }
    return {k: v.cache() for k, v in built.items()}
