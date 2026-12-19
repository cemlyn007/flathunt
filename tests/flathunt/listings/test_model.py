"""Tests for Listing.size_sqm, the single floor-area precedence rule."""

import pytest

from flathunt.listings.model import Listing


@pytest.mark.parametrize(
    ("display_size", "detail_sqm", "extracted_sqm", "expected"),
    [
        pytest.param("1,000 sq. ft.", 40.0, 50.0, 92.90304, id="display-size-first"),
        pytest.param("approx 430 sq ft", 40.0, 50.0, 40.0, id="unparseable-to-detail"),
        pytest.param("approx 430 sq ft", None, 50.0, 50.0, id="unparseable-to-extract"),
        pytest.param(None, 40.0, 50.0, 40.0, id="detail-before-extracted"),
        pytest.param("", None, 50.0, 50.0, id="empty-to-extracted"),
        pytest.param("approx 430 sq ft", None, None, None, id="unparseable-only"),
        pytest.param(None, None, None, None, id="unknown"),
    ],
)
def test_size_sqm_precedence(
    display_size: str | None,
    detail_sqm: float | None,
    extracted_sqm: float | None,
    expected: float | None,
) -> None:
    prop = Listing(
        id=1,
        source="rightmove",
        display_address="1 Test Street",
        display_size=display_size,
        detail_sqm=detail_sqm,
        extracted_sqm=extracted_sqm,
    )
    assert prop.size_sqm == (None if expected is None else pytest.approx(expected))
