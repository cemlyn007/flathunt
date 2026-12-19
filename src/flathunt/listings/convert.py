"""Build the common listing model from each site's own data."""

from typing import Any

import rightmove.models
from flathunt.listings.model import Listing
from flathunt.models import SQFT_TO_SQM
from rightmove.email_models import RightmoveProperty
from zoopla.models import ZooplaListingDetail

__all__ = [
    "from_rightmove_email",
    "from_rightmove_map",
    "from_zoopla",
    "with_rightmove_details",
]


def from_zoopla(detail: ZooplaListingDetail) -> Listing:
    """Convert a Zoopla detail page."""
    return Listing(
        id=int(detail.listing_id),
        source="zoopla",
        display_address=detail.address or "",
        property_url=detail.url,
        price_gbp=detail.price_gbp,
        bedrooms=detail.bedrooms,
        bathrooms=detail.bathrooms,
        # Zoopla rejects a listing when no photos were parsed. To keep it as
        # unknown, like Rightmove: ``len(detail.image_urls) or None``.
        photo_count=len(detail.image_urls),
        # Zoopla ignores ``has_floorplans``, because an unknown count always
        # passes. To apply it: ``len(detail.floorplan_urls)``.
        floorplan_count=None,
        latitude=detail.latitude,
        longitude=detail.longitude,
        detail_sqm=None
        if detail.floor_area_sqft is None
        else detail.floor_area_sqft * SQFT_TO_SQM,
        council_tax_band=detail.council_tax_band,
        tenure_type=detail.tenure,
    )


def from_rightmove_map(prop: rightmove.models.MapProperty) -> Listing:
    """Convert a result of Rightmove's map search."""
    return Listing(
        id=prop.id,
        source="rightmove",
        display_address=prop.display_address,
        property_url=prop.property_url,
        price_gbp=prop.price.amount if prop.price else None,
        bedrooms=prop.bedrooms,
        bathrooms=prop.bathrooms,
        photo_count=prop.number_of_images,
        floorplan_count=prop.number_of_floorplans,
        latitude=prop.location.latitude,
        longitude=prop.location.longitude,
        display_size=prop.display_size,
    )


def with_rightmove_details(
    listing: Listing,
    fetched: rightmove.models.PropertyDetailsFetchResult | None,
) -> Listing:
    """Add the detail page to a listing that came from Rightmove's map search.

    The map search already stated the bedrooms and bathrooms. When it did not,
    they stay unknown, even if the detail page has them.

    Args:
        listing: A listing made by ``from_rightmove_map``.
        fetched: Outcome of fetching the detail page, if it was attempted.
    """
    details = fetched.details if fetched else None
    return listing.model_copy(
        update={
            "detail_sqm": details.size_sqm if details else None,
            **_rightmove_detail_fields(fetched),
        }
    )


def from_rightmove_email(
    card: RightmoveProperty,
    fetched: rightmove.models.PropertyDetailsFetchResult | None,
) -> Listing:
    """Convert a card of a Rightmove alert email and the listing's detail page.

    Args:
        card: The listing as the alert email shows it.
        fetched: Outcome of fetching the detail page, if it was attempted.
    """
    details = fetched.details if fetched else None
    location = details.location if details else None
    size_sqm = details.size_sqm if details else None
    return Listing(
        id=int(card.listing_id),
        source="rightmove",
        display_address=card.address or "",
        property_url=f"/properties/{card.listing_id}",
        price_gbp=card.price_gbp,
        photo_count=card.photo_count,
        floorplan_count=card.floorplan_count,
        bedrooms=details.bedrooms if details else None,
        bathrooms=details.bathrooms if details else None,
        latitude=location.latitude if location else None,
        longitude=location.longitude if location else None,
        # To the nearest square metre, so that 74.6 passes a minimum of 75. The
        # search pipeline does not round: see ``with_rightmove_details``.
        detail_sqm=None if size_sqm is None else float(round(size_sqm)),
        **_rightmove_detail_fields(fetched),
    )


def _rightmove_detail_fields(
    fetched: rightmove.models.PropertyDetailsFetchResult | None,
) -> dict[str, Any]:
    """Return the fields that only a Rightmove detail page states."""
    if fetched is None:
        return {}
    if fetched.details is None:
        return {"is_delisted": fetched.is_delisted}
    details = fetched.details
    costs = details.living_costs
    return {
        "is_delisted": fetched.is_delisted,
        "council_tax_band": costs.council_tax_band,
        "annual_ground_rent": costs.annual_ground_rent,
        "ground_rent_review_period_in_years": costs.ground_rent_review_period_in_years,
        "ground_rent_percentage_increase": costs.ground_rent_percentage_increase,
        "annual_service_charge": costs.annual_service_charge,
        "tenure_type": details.tenure_type,
        "years_remaining_on_lease": details.years_remaining_on_lease,
    }
