"""The numbers in the dashboard's prose must be the published ones."""

import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from page_facts import DOCS, PAGES, SLOT, facts, fill


@pytest.mark.parametrize("page", PAGES)
def test_every_quoted_number_matches_the_published_data(page):
    html = (DOCS / page).read_text()
    assert html.count("data-fact=") == len(SLOT.findall(html)) > 0, "a slot is malformed"
    assert fill(html, facts()) == html, "run: python pipeline/page_facts.py"


def test_fill_replaces_only_the_named_slot_and_rejects_unknown_ones():
    html = '<p>In <b data-fact="year">1999</b>, <b>1999</b></p>'
    assert fill(html, {"year": "2024"}) == '<p>In <b data-fact="year">2024</b>, <b>1999</b></p>'
    with pytest.raises(KeyError):
        fill('<b data-fact="typo">1</b>', {"year": "2024"})


REPO = DOCS.parent


def test_the_readme_quotes_the_published_numbers():
    """Whole table rows and sentences, so a right number in the wrong place still fails."""
    d = json.loads((DOCS / "data.json").read_text())
    f, kpi, site = facts(), d["kpi"], d["site_stats"]
    states = {}
    for r in d["geo"]:
        extra, paid = states.get(r["state"], (0, 0))
        states[r["state"]] = extra + r["premium"], paid + r["pymt"]
    rate = {s: extra / (paid - extra) for s, (extra, paid) in states.items()}
    np_pa = {r["year"]: r["np_visit_share"] + r["pa_visit_share"] for r in d["trend"]}
    readme = (REPO / "README.md").read_text()
    for text in (
        f"{sum(r['n_records'] for r in d['trend']):,} records",
        f"Figures are for {f['year']}",
        f"**{-rate['AR']:.1%} below** the standard amount in Arkansas",
        f"**{rate['AK']:.1%} above** it in Alaska",
        f"top 1% hold **{kpi['lorenz_top1']:.1%}** (Gini {kpi['gini']:.3f})",
        f"about {f['cover_drug']} of national drug payments",
        f"({f['charge_np']} and {f['charge_pa']} vs {f['charge_md']})",
        f"{f['share_n']} vs {f['share_y']}",
        f"{site['o_gt_f']} of {site['n_codes']} codes",
        f"{np_pa[2020]:.1%} of office visits in 2020 to **{np_pa[2024]:.1%}** in 2024",
    ):
        assert text in readme, text


@pytest.mark.parametrize("page", ["README.md", "docs/DECISIONS.md", "docs/RUNNING.md"])
def test_links_to_repository_files_resolve(page):
    links = re.findall(r"\]\((?!https?:|#)([^)#]+)", (REPO / page).read_text())
    assert links and not [x for x in links if not (REPO / page).parent.joinpath(x).exists()]
