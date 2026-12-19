"""What is extracted with Claude for a Rightmove listing."""

from typing import Any

import pytest

import rightmove.models
from flathunt.extraction.models import ListingExtractionInput
from flathunt.sources.rightmove.extraction import (
    rightmove_extraction_input,
    rightmove_needs_description,
)
from tests.rightmove.payloads import living_costs

_DAY = 24 * 3600
_SIZE = [{"unit": "sqm", "minimumSize": 75, "maximumSize": 75}]
_COMPLETE: dict[str, Any] = {
    "bedrooms": 2,
    "bathrooms": 1,
    "tenure": {"tenureType": "LEASEHOLD", "yearsRemainingOnLease": 90},
    "livingCosts": living_costs(
        annualServiceCharge=1200, annualGroundRent=100, councilTaxBand="C"
    ),
}


def _details(**overrides: Any) -> rightmove.models.PropertyDetails:
    raw: dict[str, Any] = {
        "id": "1",
        "livingCosts": living_costs(),
        "text": {"description": "A flat"},
        "floorplans": [{"url": "http://x/1.jpg"}, {"url": "http://x/2.jpg"}],
    }
    return rightmove.models.PropertyDetails.model_validate(raw | overrides)


def _fetched(**overrides: Any) -> rightmove.models.PropertyDetailsFetchResult:
    return rightmove.models.PropertyDetailsFetchResult(details=_details(**overrides))


def _input(
    fetched: rightmove.models.PropertyDetailsFetchResult, **kwargs: Any
) -> ListingExtractionInput:
    """Describe what to extract from a page that was read."""
    result = rightmove_extraction_input("1", fetched, **kwargs)
    assert result is not None
    return result


class TestRightmoveNeedsDescription:
    def test_no_details(self) -> None:
        assert rightmove_needs_description(None) is False

    def test_all_fields_known(self) -> None:
        assert rightmove_needs_description(_details(**_COMPLETE)) is False

    @pytest.mark.parametrize("missing", ["bedrooms", "bathrooms", "tenure"])
    def test_missing_field(self, missing: str) -> None:
        known = {k: v for k, v in _COMPLETE.items() if k != missing}
        assert rightmove_needs_description(_details(**known)) is True

    @pytest.mark.parametrize(
        "unknown", ["annualServiceCharge", "annualGroundRent", "councilTaxBand"]
    )
    def test_unknown_living_cost(self, unknown: str) -> None:
        costs = _COMPLETE["livingCosts"] | {unknown: None}
        details = _details(**(_COMPLETE | {"livingCosts": costs}))
        assert rightmove_needs_description(details) is True


class TestRightmoveExtractionInput:
    def test_unknown_size_and_fields_need_both(self) -> None:
        inp = _input(_fetched())
        assert inp.listing_id == "1"
        assert inp.description == "A flat"
        assert inp.floor_plan_image_urls == ["http://x/1.jpg", "http://x/2.jpg"]
        assert inp.needs_floor_plan is True
        assert inp.needs_description is True

    @pytest.mark.parametrize(
        "fetch_result",
        [
            None,
            rightmove.models.PropertyDetailsFetchResult(),
            rightmove.models.PropertyDetailsFetchResult(is_delisted=True),
        ],
        ids=["not-attempted", "failed", "delisted"],
    )
    def test_nothing_to_extract_from_an_unread_page(self, fetch_result) -> None:
        assert rightmove_extraction_input("1", fetch_result) is None

    def test_detail_page_size_skips_floor_plan(self) -> None:
        inp = _input(_fetched(sizings=_SIZE))
        assert inp.needs_floor_plan is False

    def test_no_floor_plans_needs_no_floor_plan(self) -> None:
        inp = _input(_fetched(floorplans=[]))
        assert inp.needs_floor_plan is False

    @pytest.mark.parametrize(
        ("display_size", "needs_floor_plan"),
        [("700 sq. ft.", False), ("65 sqm", False), ("", True), ("large", True)],
    )
    def test_parseable_display_size_skips_floor_plan(
        self, display_size: str, needs_floor_plan: bool
    ) -> None:
        inp = _input(_fetched(), display_size=display_size)
        assert inp.needs_floor_plan is needs_floor_plan

    def test_empty_description_needs_no_description(self) -> None:
        inp = _input(_fetched(text={"description": ""}))
        assert inp.needs_description is False
