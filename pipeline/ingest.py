#!/usr/bin/env python
"""Download CMS releases into the landing folder, and prove each file is complete.

    python pipeline/ingest.py 2024            # one year, both source files
    python pipeline/ingest.py 2020 2021 2022
    python pipeline/ingest.py --news         # what CMS has that the dashboard was not built from

CMS's catalog says which release is current. A file is accepted only when its header and row
count (and size, where CMS states one) match what CMS reports. Its SHA-256 goes into
release.json next to it.
Notebook 00 loads it into Bronze and records it in ops/ingestion_log. A release already
recorded there is skipped, and a year CMS has republished (new URL) is fetched again.
An interrupted download of the large file resumes.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CATALOG = "https://data.cms.gov/data.json"
TITLES = {
    "provider_service": "Medicare Physician & Other Practitioners - by Provider and Service",
    "geography_service": "Medicare Physician & Other Practitioners - by Geography and Service",
}
MIN_FREE_GB = 5
PUBLISHED = REPO / "pipeline" / "releases.json"      # written by publish_dashboard.py


def releases(catalog: dict) -> dict[tuple[str, int], dict]:
    """(dataset, year) -> {url, api, modified} for every yearly CSV in the catalog."""
    found = {}
    for entry in catalog["dataset"]:
        name = next((k for k, t in TITLES.items() if entry["title"].startswith(t)), None)
        if name is None:
            continue
        by_format = {d.get("format"): d for d in entry["distribution"]}
        if not {"CSV", "API"} <= by_format.keys():
            continue
        year = int(entry["temporal"][0]["startDate"][:4])
        found[name, year] = {
            "url": by_format["CSV"]["downloadURL"],
            "api": by_format["API"]["accessURL"],
            "modified": by_format["CSV"].get("modified"),
        }
    return found


def latest_year(available) -> int:
    """The newest year with every source file. CMS does not publish them all on one day."""
    return max(year for _, year in available
               if all((name, year) in available for name in TITLES))


def news(available, published: dict[str, str]) -> list[str]:
    """One line per release CMS lists that `published` does not hold. Years before the first
    published one are left out: they were never meant to be loaded."""
    first = min(int(key.split()[1]) for key in published)
    lines = []
    for (name, year), release in sorted(available.items()):
        held = published.get(f"{name} {year}")
        if year >= first and held != release["url"]:
            lines.append(f"{name} {year}: {'republished' if held else 'new'}, {release['url']}")
    return lines


def open_url(request, attempts: int = 5):
    """urlopen that backs off when CMS says it is busy (429 or 5xx), for as long as it asks."""
    for attempt in range(1, attempts + 1):
        try:
            return urllib.request.urlopen(request, timeout=60)
        except urllib.error.HTTPError as err:
            if attempt == attempts or not (err.code == 429 or err.code >= 500):
                raise
            asked = err.headers.get("Retry-After", "")
            wait = int(asked) if asked.isdigit() else 15 * 2 ** (attempt - 1)
            print(f"CMS answered {err.code}; waiting {wait}s", flush=True)
            time.sleep(wait)


def get_json(url: str) -> dict:
    with open_url(url) as response:
        return json.load(response)


def remote_size(url: str) -> int | None:
    """Total bytes, from Content-Range. None for the small files, which CMS serves without
    a length or range support; those cannot be resumed either."""
    request = urllib.request.Request(url, headers={"Range": "bytes=0-0"})
    with open_url(request) as response:
        content_range = response.headers["Content-Range"]
        return int(content_range.rsplit("/", 1)[1]) if content_range else None


def profile(path: Path) -> tuple[str, int]:
    """(sha256, data rows) in one pass. Rows are line breaks less the header.

    A line break inside a quoted field would inflate the count and fail the comparison
    with CMS's own total, which is the safe way for that assumption to break.
    """
    digest, lines, last = hashlib.sha256(), 0, b"\n"
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 22):
            digest.update(chunk)
            lines += chunk.count(b"\n")
            last = chunk[-1:]
    return digest.hexdigest(), lines - 1 + (last != b"\n")


def verify(path: Path, header: list[str], size: int | None, rows: int) -> dict:
    """The facts recorded in release.json, or SystemExit naming the first mismatch."""
    actual = path.stat().st_size
    if size is not None and actual != size:
        raise SystemExit(f"FAIL: {path.name} is {actual:,} bytes, CMS has {size:,}")
    with path.open(newline="", encoding="utf-8-sig") as fh:
        got = next(csv.reader(fh))
    if got != header:
        raise SystemExit(f"FAIL: {path.name} header changed: {sorted(set(got) ^ set(header))}")
    sha256, counted = profile(path)
    if counted != rows:
        raise SystemExit(f"FAIL: {path.name} has {counted:,} rows, CMS reports {rows:,}")
    return {"file": path.name, "bytes": actual, "sha256": sha256, "rows": rows}


def loaded_url(root: Path, dataset: str, year: int) -> str | None:
    """URL of the release Bronze currently holds, from the ingestion log."""
    log = root / "ops" / "ingestion_log"
    if not log.exists():
        return None
    from deltalake import DeltaTable

    rows = [r for r in DeltaTable(str(log)).to_pyarrow_table().to_pylist()
            if (r["dataset"], r["source_year"]) == (dataset, year)]
    return max(rows, key=lambda r: r["loaded_at"])["url"] if rows else None


def fetch(root: Path, dataset: str, year: int, release: dict, header: list[str],
          held: str | None = None) -> None:
    """Download and verify one release, unless `held`, the URL already in Bronze, is this one."""
    label = f"{dataset} {year}"
    if held == release["url"]:
        print(f"{label}: this release is already in Bronze")
        return
    folder = root / "landing" / dataset / str(year)
    folder.mkdir(parents=True, exist_ok=True)
    path, record = folder / release["url"].rsplit("/", 1)[1], folder / "release.json"
    if (path.exists() and record.exists()
            and json.loads(record.read_text())["url"] == release["url"]):
        print(f"{label}: already downloaded and verified")
        return
    record.unlink(missing_ok=True)
    for old in folder.glob("*.csv"):
        if old != path:
            old.unlink()          # an earlier release of the same year

    size = remote_size(release["url"])
    if size is None:
        path.unlink(missing_ok=True)
    have = path.stat().st_size if path.exists() else 0
    stat = os.statvfs(folder)
    if stat.f_bavail * stat.f_frsize - ((size or 0) - have) < MIN_FREE_GB * 1e9:
        raise SystemExit(f"FAIL: {label} would leave under {MIN_FREE_GB} GB of free disk")
    if have != size:
        left = f" {(size - have) / 1e9:.2f} GB" if size else ""
        print(f"{label}: downloading{left}", flush=True)
        subprocess.run(["curl", "-sS", "-f", "-L", "-C", "-", "--retry", "5", "--retry-delay", "5",
                        "-o", str(path), release["url"]], check=True)
    rows = get_json(release["api"] + "/stats")["total_rows"]
    facts = verify(path, header, size, rows)
    record.write_text(json.dumps({"dataset": dataset, "source_year": year, "url": release["url"],
                                  "modified": release["modified"], **facts}, indent=2) + "\n")
    print(f"{label}: verified {rows:,} rows, sha256 {facts['sha256'][:12]}")


def main(argv: list[str]) -> int:
    if argv == ["--news"]:
        print("\n".join(news(releases(get_json(CATALOG)), json.loads(PUBLISHED.read_text()))))
        return 0
    if not argv or not all(a.isdigit() for a in argv):
        print(__doc__)
        return 2
    sys.path.insert(0, str(REPO / "notebooks"))
    from utils.columns import COLUMNS

    root = Path(os.getenv("LAKEHOUSE_LOCAL_ROOT") or REPO / "data" / "v2")
    available = releases(get_json(CATALOG))
    for year in map(int, argv):
        for dataset in TITLES:
            if (dataset, year) not in available:
                raise SystemExit(f"FAIL: CMS lists no {dataset} release for {year}")
            fetch(root, dataset, year, available[dataset, year], COLUMNS[dataset],
                  held=loaded_url(root, dataset, year))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
