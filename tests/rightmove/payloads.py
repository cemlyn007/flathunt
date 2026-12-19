"""Rightmove payloads and models shared by tests."""

from typing import Any

import rightmove.models


def living_costs(**overrides: Any) -> dict[str, Any]:
    """Return a detail page's ``livingCosts``, which always has every key."""
    return {
        "councilTaxExempt": False,
        "councilTaxIncluded": False,
        "annualGroundRent": None,
        "groundRentReviewPeriodInYears": None,
        "groundRentPercentageIncrease": None,
        "annualServiceCharge": None,
        "councilTaxBand": None,
        "domesticRates": None,
        **overrides,
    }


def make_property(
    *,
    id: int = 1,
    longitude: float = -0.1,
    latitude: float = 51.5,
    property_url: str | None = "/property/123",
    price_amount: int = 2000,
    price_frequency: str = "monthly",
    number_of_images: int = 3,
    number_of_floorplans: int = 1,
    display_size: str | None = None,
) -> rightmove.models.MapProperty:
    return rightmove.models.MapProperty.model_construct(
        id=id,
        location=rightmove.models.Location.model_construct(
            longitude=longitude, latitude=latitude
        ),
        property_url=property_url,
        price=rightmove.models.Price.model_construct(
            amount=price_amount, frequency=price_frequency
        ),
        number_of_images=number_of_images,
        number_of_floorplans=number_of_floorplans,
        display_size=display_size,
        display_address="1 Test Street",
        bedrooms=None,
        bathrooms=None,
    )
