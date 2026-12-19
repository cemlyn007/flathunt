"""Tests for build_html_email: escaping, links and the size shown on each card."""

from typing import Any

import pytest

from flathunt.defs.notification.email import build_html_email
from flathunt.listings.model import Listing


def _prop(**overrides: Any) -> Listing:
    fields: dict[str, Any] = {
        "id": 1,
        "source": "rightmove",
        "display_address": "1 Test Street",
    }
    return Listing(**(fields | overrides))


@pytest.mark.parametrize(
    "field",
    [
        "display_address",
        "tenure_type",
        "extracted_tenure_type",
        "council_tax_band",
        "extracted_council_tax_band",
    ],
)
def test_listing_text_is_escaped(field: str) -> None:
    body = build_html_email([_prop(**{field: "<script>x</script> & Co"})])

    assert "<script>" not in body
    assert "&lt;script&gt;x&lt;/script&gt; &amp; Co" in body


def test_rightmove_link_is_made_absolute() -> None:
    body = build_html_email([_prop(source="rightmove", property_url="/properties/1")])

    assert 'href="https://www.rightmove.co.uk/properties/1"' in body
    assert "View on Rightmove" in body
    assert "View on Zoopla" not in body


def test_zoopla_link_is_used_as_is() -> None:
    url = "https://www.zoopla.co.uk/for-sale/details/1/"
    body = build_html_email([_prop(source="zoopla", property_url=url)])

    assert f'href="{url}"' in body
    assert "View on Zoopla" in body
    assert "View on Rightmove" not in body


@pytest.mark.parametrize(
    ("source", "base"),
    [("rightmove", "https://www.rightmove.co.uk"), ("zoopla", "")],
)
def test_link_cannot_break_out_of_the_href(source: str, base: str) -> None:
    body = build_html_email([_prop(source=source, property_url='/p?a=1&b="><b>')])

    assert f'href="{base}/p?a=1&amp;b=&quot;&gt;&lt;b&gt;"' in body


def test_no_link_without_a_url() -> None:
    assert "<a " not in build_html_email([_prop(property_url=None)])


@pytest.mark.parametrize(
    ("sizes", "shown"),
    [
        ({"display_size": "80 sqm", "detail_sqm": 70.0}, "80 sqm"),
        ({"detail_sqm": 70.0, "extracted_sqm": 60.0}, "70 sqm"),
        ({"display_size": "approx 430 sq ft", "extracted_sqm": 40.0}, "40 sqm"),
        ({"display_size": "approx 430 sq ft"}, "—"),
    ],
    ids=["display-size", "detail-page", "unparseable-display-size", "unknown"],
)
def test_size_follows_the_shared_precedence(sizes: dict[str, Any], shown: str) -> None:
    assert f"&#9634; {shown}</span>" in build_html_email([_prop(**sizes)])


@pytest.mark.parametrize("source", ["rightmove", "zoopla"])
def test_size_is_shown_to_the_nearest_square_metre(source: str) -> None:
    body = build_html_email([_prop(source=source, detail_sqm=75.6)])

    assert "&#9634; 76 sqm</span>" in body


@pytest.mark.parametrize(
    ("count", "heading"), [(1, "1 new property found"), (2, "2 new properties found")]
)
def test_one_card_per_property(count: int, heading: str) -> None:
    body = build_html_email([
        _prop(id=i, display_address=f"{i} Test Street") for i in range(count)
    ])

    assert heading in body
    assert all(f"{i} Test Street" in body for i in range(count))


@pytest.mark.parametrize("source", ["rightmove", "zoopla"])
def test_only_a_listing_whose_page_was_not_read_is_marked(source: str) -> None:
    read = _prop(source=source, page_read=True)
    unread = _prop(source=source, page_read=False)
    note = "Advert page could not be read."

    assert note not in build_html_email([read])
    assert build_html_email([read, unread, read]).count(note) == 1


_SIZE = {"display_size": "80 sqm"}
_COUNTS = {"photo_count": 5, "floorplan_count": 1}
_PLACE = {"latitude": 51.5, "longitude": -0.1}


@pytest.mark.parametrize(
    ("known", "note"),
    [
        ({}, " Not checked: size, photos, floor plan, travel time.</div>"),
        (_COUNTS, " Not checked: size, travel time.</div>"),
        (_COUNTS | _PLACE, " Not checked: size.</div>"),
        (_SIZE | _COUNTS | _PLACE, "</div>"),
    ],
    ids=["zoopla-card", "rightmove-card", "map-result", "map-result-with-size"],
)
def test_unread_page_note_names_only_what_is_unknown(
    known: dict[str, Any], note: str
) -> None:
    body = build_html_email([_prop(page_read=False, **known)])

    assert f"Advert page could not be read.{note}" in body
