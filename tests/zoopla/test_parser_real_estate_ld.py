"""Tests for JSON-LD (``application/ld+json``) extraction on Zoopla listing pages.

A listing page carries one or more ``<script type="application/ld+json">`` blocks.
Each block is valid JSON-LD, which may be a single object *or* a top-level array
of entities. A delisted listing that redirects to a search/category page emits the
array form, so the extractor must tolerate both shapes rather than assuming a dict.

Regression guard: ``_parse_real_estate_ld`` previously called ``blob.get(...)``
directly and raised ``AttributeError: 'list' object has no attribute 'get'`` on the
array form, which failed the entire ``zoopla_enriched_properties`` run.
"""

import json
from typing import Any

from bs4 import BeautifulSoup

from zoopla.listing_parser import _parse_real_estate_ld, parse_zoopla_listing_html

_LISTING_URL = "https://www.zoopla.co.uk/for-sale/details/12345678/"


def _ld_script(payload: Any) -> str:
    return (
        "<html><body>"
        f'<script type="application/ld+json">{json.dumps(payload)}</script>'
        "</body></html>"
    )


# ---------------------------------------------------------------------------
# Group 1 — Object-shaped JSON-LD (the common case)
# ---------------------------------------------------------------------------


def test_object_shaped_real_estate_listing_is_returned() -> None:
    # Given  a single ld+json object of @type RealEstateListing
    # When   _parse_real_estate_ld is called
    # Then   that object is returned unchanged
    soup = BeautifulSoup(
        _ld_script({"@type": "RealEstateListing", "datePosted": "2026-07-15"}),
        "html.parser",
    )
    assert _parse_real_estate_ld(soup) == {
        "@type": "RealEstateListing",
        "datePosted": "2026-07-15",
    }


# ---------------------------------------------------------------------------
# Group 2 — Array-shaped JSON-LD (regression: must not raise)
# ---------------------------------------------------------------------------


def test_array_shaped_json_ld_finds_the_listing_entity() -> None:
    # Given  a top-level array mixing a BreadcrumbList with a RealEstateListing
    #        (a valid JSON-LD @graph-style block)
    # When   _parse_real_estate_ld is called
    # Then   the RealEstateListing entity is returned, not the breadcrumb
    soup = BeautifulSoup(
        _ld_script([
            {"@type": "BreadcrumbList", "itemListElement": []},
            {"@type": "RealEstateListing", "datePosted": "2026-07-15"},
        ]),
        "html.parser",
    )
    assert _parse_real_estate_ld(soup) == {
        "@type": "RealEstateListing",
        "datePosted": "2026-07-15",
    }


def test_array_without_a_listing_returns_empty_dict() -> None:
    # Given  a delisted listing that redirected to a search page: an array of
    #        non-listing entities (the exact shape that crashed the run)
    # When   _parse_real_estate_ld is called
    # Then   an empty dict is returned and nothing raises
    soup = BeautifulSoup(
        _ld_script([
            {"@type": "BreadcrumbList", "itemListElement": []},
            {"@type": "ItemList", "numberOfItems": 25},
        ]),
        "html.parser",
    )
    assert _parse_real_estate_ld(soup) == {}


def test_array_with_non_dict_elements_is_skipped_safely() -> None:
    # Given  an array containing scalars alongside objects (malformed but the
    #        parser must not assume every element is a dict)
    # When   _parse_real_estate_ld is called
    # Then   the scalars are skipped and the listing object is still found
    soup = BeautifulSoup(
        _ld_script([
            "https://schema.org",
            42,
            {"@type": "RealEstateListing", "datePosted": "2026-07-15"},
        ]),
        "html.parser",
    )
    assert _parse_real_estate_ld(soup)["@type"] == "RealEstateListing"


# ---------------------------------------------------------------------------
# Group 3 — Full-page parse must survive the array shape end-to-end
# ---------------------------------------------------------------------------


def test_full_page_parse_survives_array_shaped_json_ld() -> None:
    # Given  a listing page whose only ld+json block is a top-level array (the
    #        delisted-redirect shape that raised AttributeError and failed the
    #        whole zoopla_enriched_properties run)
    # When   parse_zoopla_listing_html is called
    # Then   it returns a detail for the requested listing without raising
    html = _ld_script([
        {"@type": "BreadcrumbList", "itemListElement": []},
        {"@type": "ItemList", "numberOfItems": 25},
    ])
    detail = parse_zoopla_listing_html(html, _LISTING_URL)
    assert detail.listing_id == "12345678"
