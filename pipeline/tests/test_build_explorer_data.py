"""Unit tests for the explorer Parquet builder.

These run on small synthetic pyarrow tables, not the real 9.66M-row Gold layer,
so they are fast and need no pipeline run. Parity against the real data is a
separate verification step in Task 3.
"""

import os
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from build_explorer_data import (
    DIMS,
    MANIFEST_NAME,
    build_cohorts,
    build_cube,
    build_participation_cells,
    builder_sha256,
    freshness_verdict,
    write_manifest,
)

FACT_COLS = {
    "npi": ["1", "1", "2", "3"],
    "specialty": ["Cardiology"] * 3 + ["Podiatry"],
    "provider_tier": ["Physician (MD/DO)"] * 4,
    "state_abrvtn": ["NY", "NY", "CA", "CA"],
    "ruca_bucket": ["Urban"] * 4,
    "is_rural": [False] * 4,
    "is_participating": [True, True, True, False],
    "hcpcs_cd": ["99213", "99214", "99213", "99213"],
    "is_drug": [False] * 4,
    "place_of_srvc": ["O", "F", "O", "O"],
    "Tot_Benes": [11, 12, 13, 14],
    "Tot_Srvcs": [100, 200, 300, 400],
    "Tot_Bene_Day_Srvcs": [100, 200, 300, 400],
    "Tot_Sbmtd_Chrg": [1000.0, 2000.0, 3000.0, 4000.0],
    "Tot_Mdcr_Alowd_Amt": [500.0, 600.0, 700.0, 800.0],
    "Tot_Mdcr_Pymt_Amt": [400.0, 500.0, 600.0, 700.0],
    "Tot_Mdcr_Stdzd_Amt": [390.0, 490.0, 590.0, 690.0],
}


def _full_fact():
    t = pa.table(FACT_COLS)
    return t.append_column(
        "in_top50_basket", pa.array([True, False, True, True])
    )


def test_cube_dims_keeps_basket_as_a_grouping_column():
    cube = build_cube(_full_fact(), [d for d in DIMS if d != "hcpcs_cd"])
    assert "in_top50_basket" in cube.column_names, (
        "cube_dims drops hcpcs_cd, so the basket flag must be a GROUP BY key or "
        "hero 1 becomes unreproducible"
    )
    assert "hcpcs_cd" not in cube.column_names


def test_cube_dims_preserves_totals_exactly():
    cube = build_cube(_full_fact(), [d for d in DIMS if d != "hcpcs_cd"])
    assert pc.sum(cube["Tot_Mdcr_Pymt_Amt_sum"]).as_py() == pytest.approx(2200.0)
    assert pc.sum(cube["Tot_Srvcs_sum"]).as_py() == 1000


def test_cube_dims_separates_basket_from_non_basket_rows():
    cube = build_cube(_full_fact(), [d for d in DIMS if d != "hcpcs_cd"])
    in_basket = cube.filter(pc.equal(cube["in_top50_basket"], True))
    # Rows 0, 2, 3 are in the basket: 400 + 600 + 700
    assert pc.sum(in_basket["Tot_Mdcr_Pymt_Amt_sum"]).as_py() == pytest.approx(1700.0)


def test_cubes_use_compact_types_and_keep_fractional_services():
    fact = _full_fact()
    services = fact.column_names.index("Tot_Srvcs")
    fact = fact.set_column(services, "Tot_Srvcs", pa.array([0.5, 0.25, 1.0, 2.0]))
    cube = build_cube(fact, [d for d in DIMS if d != "hcpcs_cd"])
    assert pa.types.is_dictionary(cube.schema.field("specialty").type)
    assert pa.types.is_float64(cube.schema.field("Tot_Mdcr_Pymt_Amt_sum").type)
    assert pc.sum(cube["Tot_Srvcs_sum"]).as_py() == 3.75


def test_participation_cells_keep_only_services_with_both_kinds_of_record():
    fact = pa.table({
        "specialty": ["Podiatry"] * 5,
        "hcpcs_cd": ["A", "A", "A", "B", "C"],
        "place_of_srvc": ["O", "O", "F", "O", "O"],
        "is_participating": [True, False, False, True, False],
        "Tot_Mdcr_Alowd_Amt": [100.0, 50.0, 70.0, 30.0, 0.0],
        "Tot_Mdcr_Pymt_Amt": [80.0, 30.0, 50.0, 20.0, 0.0],
    })
    # A/F has no participating record, B no non-participating one, C nothing allowed.
    assert build_participation_cells(fact).to_pylist() == [{
        "specialty": "Podiatry", "hcpcs_cd": "A", "place_of_srvc": "O",
        "allowed_nonpar": 50.0, "paid_nonpar": 30.0, "allowed_par": 100.0, "paid_par": 80.0}]


def test_cohorts_counts_distinct_providers_not_rows():
    cohorts = build_cohorts(_full_fact())
    h2 = cohorts.filter(pc.equal(cohorts["grain"], "h2")).to_pylist()
    cardio = [r for r in h2 if r["k1"] == "Cardiology" and r["k2"] == "True"]
    assert len(cardio) == 1
    # npi "1" appears twice in Cardiology; it must count once.
    assert cardio[0]["n_providers"] == 2


def test_cohorts_cover_every_panel_grain():
    grains = set(build_cohorts(_full_fact())["grain"].to_pylist())
    assert grains == {"h1", "h2", "h4", "h5"}


# ── build manifest / freshness gate ───────────────────────────────────────────
#
# The gate this replaces compared mtimes, and the merge to main made it fire on
# artifacts that were perfectly current: git rewrote every tracked file's mtime
# in one 0.17-second burst, writing docs/ before pipeline/, so all seven Parquet
# files landed 6-170 MILLISECONDS "older" than the builder while 9 of 9 value
# checks passed. These tests cover the replacement without a 95-second build.

def _fake_build(tmp_path, artifacts=("cube_dims", "cohorts"), builder_src=b"# builder\n"):
    """A throwaway data dir plus builder file, as a real build would leave them."""
    builder = tmp_path / "build_explorer_data.py"
    builder.write_bytes(builder_src)
    data = tmp_path / "data"
    data.mkdir()
    for name in artifacts:
        (data / f"{name}.parquet").write_bytes(b"parquet")
    return builder, data


def test_builder_sha256_tracks_content_not_timestamps(tmp_path):
    builder, _ = _fake_build(tmp_path)
    first = builder_sha256(builder)
    os.utime(builder, (0, 0))          # 1970; the old gate's whole input
    assert builder_sha256(builder) == first
    builder.write_bytes(b"# builder\nBASKET_SIZE = 40\n")
    assert builder_sha256(builder) != first


def test_freshness_passes_when_the_builder_is_unchanged(tmp_path, monkeypatch):
    builder, data = _fake_build(tmp_path)
    monkeypatch.setattr("build_explorer_data.builder_sha256",
                        lambda p=None: builder_sha256(builder))
    write_manifest(data, ["cube_dims", "cohorts"], "2026-09-17")
    ok, msg = freshness_verdict(data, builder)
    assert ok, msg
    assert "unchanged" in msg


def test_freshness_passes_even_when_the_parquet_is_older_than_the_builder(tmp_path,
                                                                          monkeypatch):
    # The exact shape that failed on the merge: artifacts older than the builder
    # by a hair, but built by it.
    builder, data = _fake_build(tmp_path)
    monkeypatch.setattr("build_explorer_data.builder_sha256",
                        lambda p=None: builder_sha256(builder))
    write_manifest(data, ["cube_dims", "cohorts"], None)
    for f in data.iterdir():
        os.utime(f, (1, 1))
    os.utime(builder, (10_000, 10_000))
    ok, _ = freshness_verdict(data, builder)
    assert ok, "a timestamp must not fail a content-fresh build"


def test_freshness_fails_when_the_builder_changed_after_the_build(tmp_path, monkeypatch):
    builder, data = _fake_build(tmp_path)
    monkeypatch.setattr("build_explorer_data.builder_sha256",
                        lambda p=None: builder_sha256(builder))
    write_manifest(data, ["cube_dims", "cohorts"], None)
    builder.write_bytes(b"# builder\nBASKET_SIZE = 40\n")   # the real hazard
    ok, msg = freshness_verdict(data, builder)
    assert not ok
    assert "has changed since these artifacts were built" in msg
    assert "re-run" in msg, "the message must say what to do, not just what is wrong"


def test_freshness_fails_on_a_missing_or_corrupt_manifest(tmp_path):
    builder, data = _fake_build(tmp_path)
    ok, msg = freshness_verdict(data, builder)
    assert not ok and MANIFEST_NAME in msg and "re-run" in msg
    (data / MANIFEST_NAME).write_text("{not json")
    ok, msg = freshness_verdict(data, builder)
    assert not ok and "not valid JSON" in msg and "re-run" in msg


def test_freshness_fails_when_a_listed_artifact_is_absent(tmp_path, monkeypatch):
    builder, data = _fake_build(tmp_path)
    monkeypatch.setattr("build_explorer_data.builder_sha256",
                        lambda p=None: builder_sha256(builder))
    write_manifest(data, ["cube_dims", "cohorts", "providers_drug"], None)
    ok, msg = freshness_verdict(data, builder)
    assert not ok
    assert "providers_drug" in msg and "re-run" in msg


def test_the_committed_manifest_matches_the_committed_builder():
    """The real artifacts, not a fixture: this is what the gate asserts in CI."""
    repo = Path(__file__).resolve().parents[2]
    ok, msg = freshness_verdict(repo / "docs" / "data",
                                repo / "pipeline" / "build_explorer_data.py")
    assert ok, msg
