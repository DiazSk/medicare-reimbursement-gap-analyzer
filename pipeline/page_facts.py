#!/usr/bin/env python
"""Fill the numbers quoted in the dashboard's prose from the published data.

Any element with data-fact="key" gets its text from facts(). publish_dashboard.py runs this
after writing the data, and pipeline/tests/test_page_facts.py fails if the pages disagree.

Usage:  python pipeline/page_facts.py
"""

import json
import re
from pathlib import Path

import pyarrow.parquet as pq

DOCS = Path(__file__).resolve().parent.parent / "docs"
PAGES = ("index.html", "explore.html")
SLOT = re.compile(r'(<(\w+) data-fact="(\w+)">)[^<]*(</\2>)')


def facts(docs: Path = DOCS) -> dict[str, str]:
    data = json.loads((docs / "data.json").read_text())
    kpi, em, gap = data["kpi"], data["em_averages"], data["nonpar_stats"]
    year = data["meta"]["data_year"]
    now = next(r for r in data["trend"] if r["year"] == year)
    first = data["trend"][0]

    def billions(v): return f"${v / 1e9:.1f}B"
    def np_pa(row): return f"{row['np_visit_share'] + row['pa_visit_share']:.0%}"
    def rows(name): return f"{pq.read_metadata(docs / 'data' / f'{name}.parquet').num_rows:,}"

    return {
        "year": str(year),
        "records": f"{data['meta']['source_rows']:,}",
        "share_n": f"{gap['share_n']:.1%}",
        "share_y": f"{gap['share_y']:.1%}",
        "mixed": f"{kpi['participation']['mixed']:,}",
        "unknown": f"{kpi['unknown_credential']:,}",
        "total": billions(now["total_pymt"]),
        "national": billions(now["national_pymt"]),
        "drug": billions(now["drug_pymt"]),
        "national_drug": billions(now["national_drug_pymt"]),
        "cover": f"{now['coverage_pymt']:.0%}",
        "cover_drug": f"{now['coverage_drug_pymt']:.0%}",
        **{f"{side}_{tier}": f"${em[tier][side]:.0f}"
           for side in ("charge", "allowed") for tier in ("md", "np", "pa")},
        "first_year": str(first["year"]),
        "np_pa_first": np_pa(first),
        "np_pa_last": np_pa(now),
        "rows_cube_full": rows("cube_full"),
        "rows_providers": rows("providers"),
    }


def fill(html: str, values: dict[str, str]) -> str:
    """Replace the text of every data-fact element. An unknown key raises KeyError."""
    return SLOT.sub(lambda m: m[1] + values[m[3]] + m[4], html)


def main() -> int:
    values = facts()
    for page in PAGES:
        path = DOCS / page
        path.write_text(fill(path.read_text(), values))
    print(f"Filled {len(values)} published numbers into {', '.join(PAGES)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
