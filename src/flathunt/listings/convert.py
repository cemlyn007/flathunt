"""Build the common listing model from each site's own data."""

from typing import Any

import rightmove.models
from flathunt.listings.model import Listing
from rightmove.email_models import RightmoveProperty

__all__ = ["from_rightmove_email"]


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
