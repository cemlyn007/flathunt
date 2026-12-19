"""Direct tests of the shared extraction set-up."""

import time
from typing import Any
from unittest.mock import patch

import pytest

import rightmove.models
from flathunt.anthropic_extraction import ExtractedPropertyInfo, FloorPlanResult
from flathunt.listings.extraction import (
    open_extraction_caches,
    rightmove_extraction_input,
    rightmove_needs_description,
)

_DAY = 24 * 3600
_SIZE = [{"unit": "sqm", "minimumSize": 75, "maximumSize": 75}]
_COMPLETE: dict[str, Any] = {
    "bedrooms": 2,
    "bathrooms": 1,
    "tenure": {"tenureType": "LEASEHOLD", "yearsRemainingOnLease": 90},
    "livingCosts": {
        "councilTaxExempt": False,
        "councilTaxIncluded": False,
        "annualServiceCharge": 1200,
        "annualGroundRent": 100,
        "councilTaxBand": "C",
    },
}


def _details(**overrides: Any) -> rightmove.models.PropertyDetails:
    raw: dict[str, Any] = {
        "id": "1",
        "livingCosts": {"councilTaxExempt": False, "councilTaxIncluded": False},
        "text": {"description": "A flat"},
        "floorplans": [{"url": "http://x/1.jpg"}, {"url": "http://x/2.jpg"}],
    }
    return rightmove.models.PropertyDetails.model_validate(raw | overrides)


def _fetched(**overrides: Any) -> rightmove.models.PropertyDetailsFetchResult:
    return rightmove.models.PropertyDetailsFetchResult(details=_details(**overrides))


class TestOpenExtractionCaches:
    def test_file_names(self, tmp_path) -> None:
        open_extraction_caches(tmp_path)
        open_extraction_caches(tmp_path, prefix="zoopla_")
        assert {p.name for p in tmp_path.glob("*.db")} == {
            "floor_plan_cache.db",
            "description_cache.db",
            "zoopla_floor_plan_cache.db",
            "zoopla_description_cache.db",
        }

    def test_entries_are_shared_within_a_prefix_only(self, tmp_path) -> None:
        caches = open_extraction_caches(tmp_path)
        caches.floor_plan.update([("1", FloorPlanResult(total_sqm=59.0))])
        caches.description.update([("1", ExtractedPropertyInfo(bedrooms=2))])

        reopened = open_extraction_caches(tmp_path)
        assert reopened.floor_plan.get("1") == FloorPlanResult(total_sqm=59.0)
        assert reopened.description.get("1") == ExtractedPropertyInfo(bedrooms=2)

        zoopla = open_extraction_caches(tmp_path, prefix="zoopla_")
        with pytest.raises(KeyError):
            zoopla.floor_plan.get("1")
        with pytest.raises(KeyError):
            zoopla.description.get("1")

    def test_entries_last_thirty_days(self, tmp_path) -> None:
        caches = open_extraction_caches(tmp_path)
        caches.floor_plan.update([("1", FloorPlanResult())])
        caches.description.update([("1", ExtractedPropertyInfo())])
        now = time.time()

        with patch("flathunt.cache.time.time", return_value=now + 29 * _DAY):
            caches.floor_plan.get("1")
            caches.description.get("1")
        with patch("flathunt.cache.time.time", return_value=now + 31 * _DAY):
            with pytest.raises(KeyError):
                caches.floor_plan.get("1")
            with pytest.raises(KeyError):
                caches.description.get("1")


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
        "missing", ["annualServiceCharge", "annualGroundRent", "councilTaxBand"]
    )
    def test_missing_living_cost(self, missing: str) -> None:
        costs = {k: v for k, v in _COMPLETE["livingCosts"].items() if k != missing}
        details = _details(**(_COMPLETE | {"livingCosts": costs}))
        assert rightmove_needs_description(details) is True


class TestRightmoveExtractionInput:
    def test_unknown_size_and_fields_need_both(self) -> None:
        inp = rightmove_extraction_input("1", _fetched())
        assert inp.listing_id == "1"
        assert inp.description == "A flat"
        assert inp.floor_plan_image_urls == ["http://x/1.jpg", "http://x/2.jpg"]
        assert inp.needs_floor_plan is True
        assert inp.needs_description is True

    @pytest.mark.parametrize(
        "fetch_result",
        [None, rightmove.models.PropertyDetailsFetchResult(is_delisted=True)],
        ids=["not-fetched", "delisted"],
    )
    def test_no_details_needs_nothing(self, fetch_result) -> None:
        inp = rightmove_extraction_input("1", fetch_result)
        assert inp.description is None
        assert inp.floor_plan_image_urls == []
        assert inp.needs_floor_plan is False
        assert inp.needs_description is False

    def test_detail_page_size_skips_floor_plan(self) -> None:
        inp = rightmove_extraction_input("1", _fetched(sizings=_SIZE))
        assert inp.needs_floor_plan is False

    def test_no_floor_plans_needs_no_floor_plan(self) -> None:
        inp = rightmove_extraction_input("1", _fetched(floorplans=[]))
        assert inp.needs_floor_plan is False

    @pytest.mark.parametrize(
        ("display_size", "needs_floor_plan"),
        [("700 sq. ft.", False), ("65 sqm", False), ("", True), ("large", True)],
    )
    def test_parseable_display_size_skips_floor_plan(
        self, display_size: str, needs_floor_plan: bool
    ) -> None:
        inp = rightmove_extraction_input("1", _fetched(), display_size=display_size)
        assert inp.needs_floor_plan is needs_floor_plan

    def test_empty_description_needs_no_description(self) -> None:
        inp = rightmove_extraction_input("1", _fetched(text={"description": ""}))
        assert inp.needs_description is False
