"""Conversion of Zoopla's own data to the common listing model."""

from typing import Any

import pytest

from flathunt.sources.zoopla.convert import from_zoopla
from zoopla.models import ZooplaListingDetail, ZooplaListingFetchResult, ZooplaProperty


def _fetched(**overrides: Any) -> ZooplaListingFetchResult:
    fields: dict[str, Any] = dict.fromkeys(ZooplaListingDetail.model_fields) | {
        "listing_id": "1",
        "url": "https://www.zoopla.co.uk/for-sale/details/1/",
        "key_features": [],
        "image_urls": [],
        "floorplan_urls": [],
    }
    return ZooplaListingFetchResult(detail=ZooplaListingDetail(**(fields | overrides)))


def _card(**overrides: Any) -> ZooplaProperty:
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
            _card(),
            _fetched(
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
        assert from_zoopla(_card(), _fetched()).model_dump(exclude_defaults=True) == {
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
        assert from_zoopla(_card(), fetched).model_dump(exclude_defaults=True) == {
            "id": 1,
            "source": "zoopla",
            "display_address": "Test Street, London",
            "property_url": "https://www.zoopla.co.uk/for-sale/details/1/",
            "price_gbp": 495_000,
        }

    def test_removed_advert_is_delisted(self) -> None:
        gone = ZooplaListingFetchResult(is_delisted=True)

        assert from_zoopla(_card(), gone).is_delisted
        assert not from_zoopla(_card(), _fetched()).is_delisted

    def test_card_without_address_or_price(self) -> None:
        listing = from_zoopla(_card(address=None, price_gbp=None), None)

        assert listing.display_address == ""
        assert listing.price_gbp is None
