"""Conversion of each site's own data to the common listing model."""

from typing import Any

import pytest

import rightmove.models
from flathunt.listings.convert import from_rightmove_email
from rightmove.email_models import RightmoveProperty

_PAGE: dict[str, Any] = {
    "id": "1",
    "livingCosts": {
        "councilTaxExempt": False,
        "councilTaxIncluded": False,
        "councilTaxBand": "C",
        "annualGroundRent": 250.0,
        "groundRentReviewPeriodInYears": 10,
        "groundRentPercentageIncrease": 5.0,
        "annualServiceCharge": 1800.0,
    },
    "tenure": {"tenureType": "LEASEHOLD", "yearsRemainingOnLease": 99},
    "bedrooms": 2,
    "bathrooms": 1,
    "location": {"latitude": 51.5, "longitude": -0.1},
    "sizings": [{"unit": "sqm", "minimumSize": 74.6, "maximumSize": 74.6}],
}
# What only the detail page states, under the names the listing uses.
_PAGE_ONLY = {
    "council_tax_band": "C",
    "annual_ground_rent": 250.0,
    "ground_rent_review_period_in_years": 10,
    "ground_rent_percentage_increase": 5.0,
    "annual_service_charge": 1800.0,
    "tenure_type": "LEASEHOLD",
    "years_remaining_on_lease": 99,
}


def _fetched(**overrides: Any) -> rightmove.models.PropertyDetailsFetchResult:
    return rightmove.models.PropertyDetailsFetchResult(
        details=rightmove.models.PropertyDetails.model_validate(_PAGE | overrides)
    )


def _card(**overrides: Any) -> RightmoveProperty:
    fields: dict[str, Any] = {
        "listing_id": "1",
        "url": "https://www.rightmove.co.uk/properties/1",
        "image_url": None,
        "price_gbp": 500_000,
        "price_text": "£500,000",
        "price_qualifier": None,
        "is_reduced": False,
        "property_type": None,
        "address": "1 Test Street",
        "marketed_by": None,
        "agent_phone": None,
        "photo_count": 12,
        "floorplan_count": 0,
    }
    return RightmoveProperty(**(fields | overrides))


class TestRightmoveEmail:
    def test_combines_the_card_with_the_detail_page(self) -> None:
        assert from_rightmove_email(_card(), _fetched()).model_dump(
            exclude_defaults=True
        ) == {
            "id": 1,
            "source": "rightmove",
            "display_address": "1 Test Street",
            "property_url": "/properties/1",
            "price_gbp": 500_000,
            "photo_count": 12,
            "floorplan_count": 0,
            "bedrooms": 2,
            "bathrooms": 1,
            "latitude": 51.5,
            "longitude": -0.1,
            "detail_sqm": 75.0,
            **_PAGE_ONLY,
        }

    @pytest.mark.parametrize(
        ("fetched", "is_delisted"),
        [
            (None, False),
            (rightmove.models.PropertyDetailsFetchResult(), False),
            (rightmove.models.PropertyDetailsFetchResult(is_delisted=True), True),
        ],
        ids=["not-attempted", "failed", "delisted"],
    )
    def test_without_a_page_only_the_card_is_known(
        self,
        fetched: rightmove.models.PropertyDetailsFetchResult | None,
        is_delisted: bool,
    ) -> None:
        card = _card(
            address=None, price_gbp=None, photo_count=None, floorplan_count=None
        )
        listing = from_rightmove_email(card, fetched)

        assert listing.is_delisted is is_delisted
        assert listing.model_dump(exclude_defaults=True, exclude={"is_delisted"}) == {
            "id": 1,
            "source": "rightmove",
            "display_address": "",
            "property_url": "/properties/1",
        }
