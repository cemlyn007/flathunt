"""The shared final step. ``test_listing_filter_contract`` runs it in each pipeline."""

import logging
from typing import Any

import pytest

from flathunt.commute.matching import MatchedProperty
from flathunt.defs.resources import SearchCriteriaResource
from flathunt.extraction.models import (
    ExtractedAttributes,
    ExtractedPropertyInfo,
    FloorPlanResult,
)
from flathunt.listings.final import FinalMatches, final_matches
from flathunt.listings.model import Listing

_LOG = logging.getLogger(__name__)
_EXTRACTED = ExtractedAttributes(
    floor_plan=FloorPlanResult(
        total_sqm=80.0, breakdown_csv="40.0,40.0", below_ground=False
    ),
    description=ExtractedPropertyInfo(
        tenure_type="LEASEHOLD",
        years_remaining_on_lease=85,
        annual_service_charge=1200.0,
        annual_ground_rent=150.0,
        council_tax_band="C",
        bedrooms=2,
        bathrooms=1,
    ),
)


def _listing(id: int = 1, **overrides: Any) -> Listing:
    return Listing(
        id=id, source="rightmove", display_address=f"{id} Test Street", **overrides
    )


def _final(
    listing: Listing,
    attributes: ExtractedAttributes | None = None,
    *,
    min_square_meters: float = 75.0,
) -> FinalMatches:
    return final_matches(
        [MatchedProperty(property_id=listing.id, commute_durations=[20, None])],
        [listing],
        {} if attributes is None else {str(listing.id): attributes},
        SearchCriteriaResource(min_square_meters=min_square_meters),
        _LOG,
    )


def test_merges_everything_that_was_extracted() -> None:
    [merged] = _final(_listing(), _EXTRACTED).listings

    assert merged == _listing(
        commute_durations=[20, None],
        is_below_ground=False,
        extracted_sqm=80.0,
        extracted_sqm_breakdown="40.0,40.0",
        extracted_tenure_type="LEASEHOLD",
        extracted_years_remaining_on_lease=85,
        extracted_annual_service_charge=1200.0,
        extracted_annual_ground_rent=150.0,
        extracted_council_tax_band="C",
        bedrooms=2,
        bathrooms=1,
    )


def test_stated_bedrooms_and_bathrooms_win() -> None:
    [merged] = _final(_listing(bedrooms=3, bathrooms=0), _EXTRACTED).listings

    assert (merged.bedrooms, merged.bathrooms) == (3, 0)


@pytest.mark.parametrize("attributes", [None, ExtractedAttributes()])
def test_nothing_extracted_adds_only_the_commute(
    attributes: ExtractedAttributes | None,
) -> None:
    assert _final(_listing(), attributes).listings == [
        _listing(commute_durations=[20, None])
    ]


@pytest.mark.parametrize(
    ("sizes", "extracted_sqm", "kept"),
    [
        pytest.param({"detail_sqm": 40.0}, None, False, id="detail-too-small"),
        pytest.param({"detail_sqm": 40.0}, 90.0, False, id="detail-beats-extracted"),
        pytest.param(
            {"display_size": "80 sqm", "detail_sqm": 40.0},
            40.0,
            True,
            id="display-beats-both",
        ),
        pytest.param(
            {"display_size": "approx 430 sq ft"},
            40.0,
            False,
            id="unparseable-display-uses-extracted",
        ),
        pytest.param(
            {"display_size": "approx 430 sq ft"},
            None,
            True,
            id="only-an-unparseable-display",
        ),
    ],
)
def test_size_filter_uses_the_best_known_size(
    sizes: dict[str, Any], extracted_sqm: float | None, kept: bool
) -> None:
    attributes = ExtractedAttributes(
        floor_plan=FloorPlanResult(total_sqm=extracted_sqm)
    )

    assert bool(_final(_listing(**sizes), attributes).listings) is kept


def test_only_matched_listings_are_merged_in_matched_order() -> None:
    """A matched ID that is not a candidate is skipped and not counted."""
    final = final_matches(
        [MatchedProperty(property_id=i, commute_durations=[i]) for i in (3, 99, 1, 4)],
        [_listing(1), _listing(2), _listing(3), _listing(4, is_delisted=True)],
        {},
        SearchCriteriaResource(),
        _LOG,
    )

    assert [(p.id, p.commute_durations) for p in final.listings] == [(3, [3]), (1, [1])]
    assert final.merged_count == 3
