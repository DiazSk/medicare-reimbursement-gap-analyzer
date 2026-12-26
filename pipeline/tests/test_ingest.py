"""The checks that stand between a CMS download and Bronze, each shown to reject something."""

import io
import json
import urllib.error

import pytest

from pipeline import ingest

HEADER = ["a", "b"]


def write(tmp_path, text):
    path = tmp_path / "f.csv"
    path.write_text(text)
    return path


def entry(title, year, url):
    return {"title": f"{title} : {year + 2}-12-01",
            "temporal": [{"startDate": f"{year}-01-01"}],
            "distribution": [{"format": "CSV", "downloadURL": url, "modified": "2026-05-21"},
                             {"format": "API", "accessURL": f"{url}/api"}]}


def test_releases_finds_both_files_by_data_year_and_ignores_other_datasets():
    service, geography = ingest.TITLES.values()
    found = ingest.releases({"dataset": [
        entry(service, 2024, "s24"), entry(service, 2023, "s23"), entry(geography, 2024, "g24"),
        entry("Medicare Physician & Other Practitioners - by Provider", 2024, "other")]})
    assert {k: v["url"] for k, v in found.items()} == {
        ("provider_service", 2024): "s24", ("provider_service", 2023): "s23",
        ("geography_service", 2024): "g24"}


def test_the_latest_year_needs_both_files():
    both = [(name, year) for name in ingest.TITLES for year in (2023, 2024)]
    assert ingest.latest_year([*both, ("provider_service", 2025)]) == 2024


def test_news_names_new_and_republished_releases_only():
    published = {"provider_service 2023": "p23", "provider_service 2024": "p24"}
    cms = {("provider_service", 2019): {"url": "p19"}, ("provider_service", 2023): {"url": "p23-v2"},
           ("provider_service", 2024): {"url": "p24"}, ("provider_service", 2025): {"url": "p25"}}
    assert ingest.news(cms, published) == ["provider_service 2023: republished, p23-v2",
                                           "provider_service 2025: new, p25"]


@pytest.mark.parametrize("text, rows", [("a,b\n1,2\n3,4\n", 2), ("a,b\n1,2\n3,4", 2), ("a,b\n", 0)])
def test_rows_are_counted_with_or_without_a_final_newline(tmp_path, text, rows):
    assert ingest.profile(write(tmp_path, text))[1] == rows


def test_a_complete_file_is_accepted_and_described(tmp_path):
    path = write(tmp_path, "a,b\n1,2\n")
    facts = ingest.verify(path, HEADER, size=8, rows=1)
    assert facts["rows"] == 1 and len(facts["sha256"]) == 64


@pytest.mark.parametrize("text, size, rows, why", [
    ("a,b\n1,2\n", 9, 1, "bytes"),
    ("a,c\n1,2\n", 8, 1, "header"),
    ("a,b\n1,2\n", 8, 2, "rows"),
])
def test_a_wrong_file_is_rejected(tmp_path, text, size, rows, why):
    with pytest.raises(SystemExit, match=why):
        ingest.verify(write(tmp_path, text), HEADER, size, rows)


@pytest.fixture
def cms(tmp_path, monkeypatch):
    """CMS, without the network: `served` is the file, `downloads` counts fetches."""
    state = {"served": "a,b\n1,2\n", "downloads": 0}

    def curl(cmd, check):
        state["downloads"] += 1
        with open(cmd[cmd.index("-o") + 1], "w") as fh:
            fh.write(state["served"])

    monkeypatch.setattr(ingest, "remote_size", lambda url: len(state["served"]))
    monkeypatch.setattr(ingest, "get_json", lambda url: {"total_rows": 1})
    monkeypatch.setattr(ingest.subprocess, "run", curl)
    return state


def fetch(root, url="http://cms/v1/f.csv", held=None):
    ingest.fetch(root, "provider_service", 2024, {"url": url, "api": "x", "modified": None}, HEADER,
                 held)
    return root / "landing" / "provider_service" / "2024"


def test_a_verified_file_is_not_downloaded_twice(tmp_path, cms):
    folder = fetch(tmp_path)
    fetch(tmp_path)
    assert cms["downloads"] == 1
    assert json.loads((folder / "release.json").read_text())["rows"] == 1


def test_a_republished_year_replaces_the_old_file(tmp_path, cms):
    fetch(tmp_path)
    folder = fetch(tmp_path, "http://cms/v2/g.csv")
    assert [p.name for p in folder.glob("*.csv")] == ["g.csv"]
    assert cms["downloads"] == 2


def test_a_release_already_in_bronze_is_skipped(tmp_path, cms):
    fetch(tmp_path, held="http://cms/v1/f.csv")
    assert cms["downloads"] == 0


def test_a_nearly_full_disk_stops_before_downloading(tmp_path, cms, monkeypatch):
    monkeypatch.setattr(ingest, "MIN_FREE_GB", 10**9)
    with pytest.raises(SystemExit, match="free disk"):
        fetch(tmp_path)
    assert cms["downloads"] == 0


def test_a_file_without_a_stated_size_is_fetched_whole(tmp_path, cms, monkeypatch):
    folder = tmp_path / "landing" / "provider_service" / "2024"
    folder.mkdir(parents=True)
    (folder / "f.csv").write_text("a,b\n1")              # left by an interrupted download
    real = ingest.subprocess.run

    def curl(cmd, check):
        assert not (folder / "f.csv").exists()            # nothing for curl to resume
        real(cmd, check)

    monkeypatch.setattr(ingest, "remote_size", lambda url: None)
    monkeypatch.setattr(ingest.subprocess, "run", curl)
    fetch(tmp_path)
    assert json.loads((folder / "release.json").read_text())["bytes"] == 8


def test_a_busy_server_is_waited_for_and_a_missing_file_is_not(monkeypatch):
    waits, answers = [], []

    def urlopen(request, timeout):
        answer = answers.pop(0)
        if isinstance(answer, tuple):
            raise urllib.error.HTTPError("url", answer[0], "", answer[1], None)
        return io.BytesIO(answer)

    monkeypatch.setattr(ingest.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(ingest.time, "sleep", waits.append)

    answers[:] = [(429, {"Retry-After": "7"}), (503, {}), b"{}"]
    assert ingest.get_json("url") == {}
    assert waits == [7, 30]

    answers[:] = [(404, {})]
    with pytest.raises(urllib.error.HTTPError):
        ingest.get_json("url")
    assert waits == [7, 30]
