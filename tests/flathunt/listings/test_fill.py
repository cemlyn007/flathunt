"""The fill rate of a batch of listings, whichever site they are on."""

from typing import Any

from flathunt.listings.fill import listing_fill_report
from flathunt.listings.model import Listing


def _batch(count: int, **overrides: Any) -> list[Listing]:
    fields: dict[str, Any] = {
        "id": 1,
        "source": "zoopla",
        "display_address": "1 Test Street",
        "price_gbp": 500_000,
        "latitude": 51.5,
        "longitude": -0.1,
        "bedrooms": 2,
        "description": "A bright flat.",
        "floorplan_count": 1,
        "page_read": True,
    }
    return [Listing(**(fields | overrides)) for _ in range(count)]


def test_complete_batch_passes() -> None:
    report = listing_fill_report(_batch(10))

    assert report.passed
    assert (report.attempted, report.failed) == (10, 0)
    assert set(report.missing.values()) == {0}


def test_no_listings_passes() -> None:
    assert listing_fill_report([]).passed


def test_delisted_listings_are_left_out() -> None:
    report = listing_fill_report(
        _batch(8, is_delisted=True, page_read=False) + _batch(2)
    )

    assert (report.attempted, report.failed) == (2, 0)
    assert report.passed


def test_fields_are_measured_over_the_pages_that_were_read() -> None:
    """Three of four read pages lack a floor plan, next to six unread ones."""
    report = listing_fill_report(
        _batch(6, page_read=False, floorplan_count=None, description=None)
        + _batch(3, floorplan_count=0)
        + _batch(1)
    )

    assert report.missing["floorplans"] == 3
    assert report.missing["description"] == 0
    assert report.problems == [
        "6 of 10 detail pages could not be fetched or parsed",
        "3 of 4 parsed listings have no floorplans",
    ]


def test_a_few_listings_without_floor_plans_pass() -> None:
    assert listing_fill_report(_batch(2, floorplan_count=0) + _batch(2)).passed
    assert listing_fill_report(_batch(3, floorplan_count=0) + _batch(9)).passed
    assert not listing_fill_report(_batch(3, floorplan_count=0) + _batch(8)).passed


def test_up_to_half_may_have_no_bedroom_count() -> None:
    """Studios and plots are listed without one."""
    assert listing_fill_report(_batch(5, bedrooms=None) + _batch(5)).passed
    assert not listing_fill_report(_batch(6, bedrooms=None) + _batch(4)).passed
