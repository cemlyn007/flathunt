"""Build the common listing model from each site's own data.

Sites may only differ here, in what they let us know about a listing. What to do
with that knowledge is decided for all of them in ``flathunt.listings.filters``.
"""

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
        photo_count=len(detail.image_urls),
        floorplan_count=len(detail.floorplan_urls),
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


def from_rightmove_email(
    card: RightmoveProperty,
    fetched: rightmove.models.PropertyDetailsFetchResult | None,
) -> Listing:
    """Convert a card of a Rightmove alert email and the listing's advert page.

    Args:
        card: The listing as the alert email shows it.
        fetched: Outcome of fetching the advert page, if it was attempted.
    """
    return with_rightmove_details(
        Listing(
            id=int(card.listing_id),
            source="rightmove",
            display_address=card.address or "",
            property_url=f"/properties/{card.listing_id}",
            price_gbp=card.price_gbp,
            photo_count=card.photo_count,
            floorplan_count=card.floorplan_count,
        ),
        fetched,
    )


def with_rightmove_details(
    listing: Listing,
    fetched: rightmove.models.PropertyDetailsFetchResult | None,
) -> Listing:
    """Add what the advert page states to a listing from a search or an email.

    Args:
        listing: The listing as the map search or the alert email shows it.
        fetched: Outcome of fetching the advert page, if it was attempted.
    """
    if fetched is None:
        return listing
    updates: dict[str, Any] = {"is_delisted": fetched.is_delisted}
    if (details := fetched.details) is not None:
        costs = details.living_costs
        updates |= {
            # The page shows the floor plans themselves, so its count replaces
            # the one on the card or map.
            "floorplan_count": len(details.floorplans),
            "detail_sqm": details.size_sqm,
            "council_tax_band": costs.council_tax_band,
            "annual_ground_rent": costs.annual_ground_rent,
            "ground_rent_review_period_in_years": (
                costs.ground_rent_review_period_in_years
            ),
            "ground_rent_percentage_increase": costs.ground_rent_percentage_increase,
            "annual_service_charge": costs.annual_service_charge,
            "tenure_type": details.tenure_type,
            "years_remaining_on_lease": details.years_remaining_on_lease,
        }
        if listing.bedrooms is None:
            updates["bedrooms"] = details.bedrooms
        if listing.bathrooms is None:
            updates["bathrooms"] = details.bathrooms
        if listing.latitude is None and details.location is not None:
            updates["latitude"] = details.location.latitude
            updates["longitude"] = details.location.longitude
    return listing.model_copy(update=updates)
