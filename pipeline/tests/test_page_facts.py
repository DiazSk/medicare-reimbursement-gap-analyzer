"""The numbers in the dashboard's prose must be the published ones."""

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
