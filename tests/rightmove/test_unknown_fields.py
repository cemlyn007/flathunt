"""How the models cope with Rightmove changing the fields it returns."""

import copy
from typing import Any
from unittest.mock import AsyncMock

import pydantic
import pytest

from rightmove.api import Rightmove, SearchQuery
from rightmove.models import ListingProperty, LivingCosts, MapProperty
from tests.rightmove.payloads import living_costs

_QUERY = SearchQuery(location_identifier="OUTCODE^1864", is_fetching=True)

_IMAGE = {"url": "a.jpg", "caption": None, "srcUrl": "https://media/a.jpg"}

# A listing as returned by both search endpoints, reduced to the fields the
# models require.
_PROPERTY: dict[str, Any] = {
    "id": 1,
    "location": {"latitude": 51.5, "longitude": -0.1},
    "bedrooms": 2,
    "bathrooms": None,
    "numberOfImages": 5,
    "numberOfFloorplans": 1,
    "numberOfVirtualTours": 0,
    "summary": "A flat.",
    "displayAddress": "1 Test Street",
    "countryCode": "GB",
    "images": [_IMAGE],
    "propertyImages": {
        "images": [_IMAGE],
        "mainImageSrc": "https://media/a.jpg",
        "mainMapImageSrc": "https://media/a.jpg",
    },
    "price": {
        "amount": 2000,
        "frequency": "monthly",
        "currencyCode": "GBP",
        "displayPrices": [{"displayPrice": "£2,000 pcm", "displayPriceQualifier": ""}],
    },
    "premiumListing": False,
    "featuredProperty": False,
    "customer": {"development": False, "commercial": False, "buildToRentBenefits": []},
    "auction": False,
    "displaySize": "",
    "propertyUrl": "/properties/1",
    "channel": "RENT",
    "saved": False,
    "onlineViewingsAvailable": False,
    "lozengeModel": {"matchingLozenges": []},
    "transactionType": "rent",
}


def _property_with_unknown_fields() -> dict[str, Any]:
    """Return a listing with the fields Rightmove added by December 2026, and one it has not."""
    prop = copy.deepcopy(_PROPERTY)
    prop["ukCountry"] = "England"
    prop["virtualTours"] = [{"url": "https://tour", "provider": "YOUTUBE"}]
    prop["customer"]["buildToRentListing"] = False
    prop["customer"]["premiumListingFeatures"] = ["KEY_FEATURES", "VIDEO"]
    prop["price"]["displayPrices"][0]["abbreviatedPrice"] = "£2k"
    prop["productLabel"] = {
        "productLabelText": None,
        "spotlightLabel": False,
        "fieldNobodyHasSeen": 1,
    }
    prop["fieldNobodyHasSeen"] = {"nested": [1, 2, 3]}
    return prop


def _client_returning(
    prop: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> Rightmove:
    listing_results = {"properties": [prop], "resultCount": "1"}
    map_results = {
        "geoJsonProperties": {"features": [{"properties": prop}]},
        "resultCount": "1",
    }
    client = Rightmove()
    monkeypatch.setattr(
        client._raw_api,
        "listing_search",
        AsyncMock(return_value=(listing_results, False)),
    )
    monkeypatch.setattr(
        client._raw_api, "map_search", AsyncMock(return_value=map_results)
    )
    return client


async def test_searches_ignore_unknown_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    known = _client_returning(_PROPERTY, monkeypatch)
    extended = _client_returning(_property_with_unknown_fields(), monkeypatch)

    (listing,) = await extended.search(_QUERY)
    assert listing.id == 1
    assert "fieldNobodyHasSeen" not in listing.model_dump()
    assert await extended.map_search(_QUERY) == await known.map_search(_QUERY)
    assert await extended.search_incremental(
        _QUERY, frozenset()
    ) == await known.search_incremental(_QUERY, frozenset())


def test_living_costs_ignore_unknown_fields() -> None:
    extended = LivingCosts.model_validate(living_costs(fieldNobodyHasSeen=1))
    assert extended == LivingCosts.model_validate(living_costs())


@pytest.mark.parametrize("model", [ListingProperty, MapProperty])
@pytest.mark.parametrize(
    "field",
    [
        "id",
        "location",
        "price",
        "propertyUrl",
        "displayAddress",
        "numberOfImages",
        "numberOfFloorplans",
        "bedrooms",
        "bathrooms",
        "displaySize",
    ],
)
def test_renamed_search_field_fails(
    model: type[ListingProperty | MapProperty], field: str
) -> None:
    prop = copy.deepcopy(_PROPERTY)
    prop[f"{field}V2"] = prop.pop(field)

    with pytest.raises(pydantic.ValidationError) as exc_info:
        model.model_validate(prop)

    assert [(e["type"], e["loc"]) for e in exc_info.value.errors()] == [
        ("missing", (field,))
    ]


@pytest.mark.parametrize(
    "field",
    [
        "annualGroundRent",
        "groundRentReviewPeriodInYears",
        "groundRentPercentageIncrease",
        "annualServiceCharge",
        "councilTaxBand",
    ],
)
def test_renamed_living_costs_field_fails(field: str) -> None:
    costs = living_costs()
    costs[f"{field}V2"] = costs.pop(field)

    with pytest.raises(pydantic.ValidationError) as exc_info:
        LivingCosts.model_validate(costs)

    assert [(e["type"], e["loc"]) for e in exc_info.value.errors()] == [
        ("missing", (field,))
    ]
