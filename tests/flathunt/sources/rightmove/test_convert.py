"""Conversion of each site's own data to the common listing model."""

from datetime import UTC, datetime
from typing import Any, ClassVar

import pytest

import rightmove.models
from flathunt.sources.rightmove.convert import (
    from_rightmove_email,
    from_rightmove_map,
    from_zoopla,
    unique_cards,
    with_rightmove_details,
)
from rightmove.email_models import RightmoveProperty, RightmovePropertyAlert
from tests.rightmove.payloads import living_costs
from zoopla.models import ZooplaListingDetail, ZooplaListingFetchResult, ZooplaProperty

_PAGE: dict[str, Any] = {
    "id": "1",
    "livingCosts": living_costs(
        councilTaxBand="C",
        annualGroundRent=250.0,
        groundRentReviewPeriodInYears=10,
        groundRentPercentageIncrease=5.0,
        annualServiceCharge=1800.0,
    ),
    "tenure": {"tenureType": "LEASEHOLD", "yearsRemainingOnLease": 99},
    "text": {"description": "A bright flat."},
    "bedrooms": 2,
    "bathrooms": 1,
    "location": {"latitude": 51.5, "longitude": -0.1},
    "floorplans": [{"url": "https://media.rightmove.co.uk/plan.png"}],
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
    "description": "A bright flat.",
    "page_read": True,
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
            "floorplan_count": 1,
            "bedrooms": 2,
            "bathrooms": 1,
            "latitude": 51.5,
            "longitude": -0.1,
            "detail_sqm": 74.6,
            **_PAGE_ONLY,
        }

    @pytest.mark.parametrize("on_card", [None, 0, 1])
    def test_floor_plans_are_counted_on_the_page(self, on_card: int | None) -> None:
        card = _card(floorplan_count=on_card)

        with_plan = from_rightmove_email(card, _fetched())
        assert with_plan.floorplan_count == 1
        without_plan = from_rightmove_email(card, _fetched(floorplans=[]))
        assert without_plan.floorplan_count == 0
        unread = from_rightmove_email(
            card, rightmove.models.PropertyDetailsFetchResult()
        )
        assert unread.floorplan_count == on_card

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


class TestRightmoveSearch:
    _PROP = rightmove.models.MapProperty.model_construct(
        id=1,
        display_address="1 Test Street",
        property_url="/properties/1#/?channel=RES_BUY",
        price=rightmove.models.Price(amount=500_000, frequency="not specified"),
        number_of_images=12,
        number_of_floorplans=0,
        location=rightmove.models.Location(latitude=51.5, longitude=-0.1),
        display_size="1,000 sq. ft.",
        bedrooms=None,
        bathrooms=None,
    )
    _EXPECTED: ClassVar[dict[str, Any]] = {
        "id": 1,
        "source": "rightmove",
        "display_address": "1 Test Street",
        "property_url": "/properties/1#/?channel=RES_BUY",
        "price_gbp": 500_000,
        "photo_count": 12,
        "floorplan_count": 0,
        "latitude": 51.5,
        "longitude": -0.1,
        "display_size": "1,000 sq. ft.",
    }

    def test_map_result(self) -> None:
        listing = from_rightmove_map(self._PROP)

        assert listing.model_dump(exclude_defaults=True) == self._EXPECTED

    def test_page_adds_what_the_map_does_not_state(self) -> None:
        listing = with_rightmove_details(from_rightmove_map(self._PROP), _fetched())

        assert listing.model_dump(exclude_defaults=True) == {
            **self._EXPECTED,
            "floorplan_count": 1,
            "detail_sqm": 74.6,
            "bedrooms": 2,
            "bathrooms": 1,
            **_PAGE_ONLY,
        }

    def test_page_does_not_replace_what_the_map_states(self) -> None:
        listing = with_rightmove_details(
            from_rightmove_map(self._PROP).model_copy(
                update={"bedrooms": 0, "bathrooms": 3}
            ),
            _fetched(location={"latitude": 1.0, "longitude": 2.0}),
        )

        assert (listing.bedrooms, listing.bathrooms) == (0, 3)
        assert (listing.latitude, listing.longitude) == (51.5, -0.1)

    @pytest.mark.parametrize("is_delisted", [False, True])
    def test_without_a_page_the_map_result_stays(self, is_delisted: bool) -> None:
        listing = with_rightmove_details(
            from_rightmove_map(self._PROP),
            rightmove.models.PropertyDetailsFetchResult(is_delisted=is_delisted),
        )

        assert listing.is_delisted is is_delisted
        assert (
            listing.model_dump(exclude_defaults=True, exclude={"is_delisted"})
            == self._EXPECTED
        )


def _zoopla(**overrides: Any) -> ZooplaListingFetchResult:
    fields: dict[str, Any] = dict.fromkeys(ZooplaListingDetail.model_fields) | {
        "listing_id": "1",
        "url": "https://www.zoopla.co.uk/for-sale/details/1/",
        "key_features": [],
        "image_urls": [],
        "floorplan_urls": [],
    }
    return ZooplaListingFetchResult(detail=ZooplaListingDetail(**(fields | overrides)))


def _zoopla_card(**overrides: Any) -> ZooplaProperty:
    fields: dict[str, Any] = dict.fromkeys(ZooplaProperty.model_fields) | {
        "listing_id": "1",
        "url": "https://www.zoopla.co.uk/for-sale/details/1/",
        "price_text": "£495,000",
        "price_gbp": 495_000,
        "address": "Test Street, London",
    }
    return ZooplaProperty(**(fields | overrides))


class TestZoopla:
    def test_the_page_is_used_when_it_was_read(self) -> None:
        listing = from_zoopla(
            _zoopla_card(),
            _zoopla(
                address="1 Test Street",
                price_gbp=500_000,
                bedrooms=2,
                bathrooms=1,
                floor_area_sqft=1_000,
                tenure="leasehold",
                council_tax_band="C",
                description="A bright flat.",
                image_urls=["a", "b", "c"],
                floorplan_urls=["d"],
                latitude=51.5,
                longitude=-0.1,
            ),
        )

        assert listing.model_dump(exclude_defaults=True) == {
            "id": 1,
            "source": "zoopla",
            "display_address": "1 Test Street",
            "property_url": "https://www.zoopla.co.uk/for-sale/details/1/",
            "price_gbp": 500_000,
            "photo_count": 3,
            "floorplan_count": 1,
            "bedrooms": 2,
            "bathrooms": 1,
            "latitude": 51.5,
            "longitude": -0.1,
            "detail_sqm": pytest.approx(92.90304),
            "tenure_type": "leasehold",
            "council_tax_band": "C",
            "description": "A bright flat.",
            "page_read": True,
        }

    def test_page_without_photos_or_floor_plans_is_known_to_have_none(self) -> None:
        assert from_zoopla(_zoopla_card(), _zoopla()).model_dump(
            exclude_defaults=True
        ) == {
            "id": 1,
            "source": "zoopla",
            "display_address": "",
            "property_url": "https://www.zoopla.co.uk/for-sale/details/1/",
            "photo_count": 0,
            "floorplan_count": 0,
            "page_read": True,
        }

    @pytest.mark.parametrize("fetched", [None, ZooplaListingFetchResult()])
    def test_unread_page_leaves_everything_but_the_card_unknown(
        self, fetched: ZooplaListingFetchResult | None
    ) -> None:
        """Photos and floor plans are unknown then, not zero."""
        assert from_zoopla(_zoopla_card(), fetched).model_dump(
            exclude_defaults=True
        ) == {
            "id": 1,
            "source": "zoopla",
            "display_address": "Test Street, London",
            "property_url": "https://www.zoopla.co.uk/for-sale/details/1/",
            "price_gbp": 495_000,
        }

    def test_removed_advert_is_delisted(self) -> None:
        gone = ZooplaListingFetchResult(is_delisted=True)

        assert from_zoopla(_zoopla_card(), gone).is_delisted
        assert not from_zoopla(_zoopla_card(), _zoopla()).is_delisted

    def test_card_without_address_or_price(self) -> None:
        listing = from_zoopla(_zoopla_card(address=None, price_gbp=None), None)

        assert listing.display_address == ""
        assert listing.price_gbp is None


def test_unique_cards_keeps_the_first_card_of_each_listing() -> None:
    def alert(*cards: RightmoveProperty) -> RightmovePropertyAlert:
        return RightmovePropertyAlert(
            message_id="",
            subject="",
            received_at=datetime(2026, 1, 1, tzinfo=UTC),
            properties=list(cards),
        )

    first, other, repeat = _card(), _card(listing_id="2"), _card(price_gbp=1)

    assert unique_cards([alert(first, other), alert(repeat)]) == {
        "1": first,
        "2": other,
    }
