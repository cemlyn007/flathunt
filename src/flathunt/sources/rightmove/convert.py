"""Build the common listing model from each site's own data.

Sites may only differ here, in what they let us know about a listing. What to do
with that knowledge is decided for all of them in ``flathunt.listings.filters``.
"""

from collections.abc import Iterable, Mapping, Sequence
from typing import Any, Protocol

import rightmove.models
from flathunt.listings.model import Listing
from flathunt.listings.size import SQFT_TO_SQM
from rightmove.email_models import RightmoveProperty, RightmovePropertyAlert
from zoopla.models import ZooplaListingFetchResult, ZooplaProperty, ZooplaPropertyAlert

__all__ = [
    "from_rightmove_alerts",
    "from_rightmove_email",
    "from_rightmove_map",
    "from_zoopla",
    "from_zoopla_alerts",
    "unique_cards",
    "with_rightmove_details",
]


class _Card(Protocol):
    @property
    def listing_id(self) -> str: ...


class _Alert[C: _Card](Protocol):
    @property
    def properties(self) -> Sequence[C]: ...


def unique_cards[C: _Card](alerts: Iterable[_Alert[C]]) -> dict[str, C]:
    """Return the cards of the alert emails by listing ID, the first of each."""
    cards: dict[str, C] = {}
    for alert in alerts:
        for card in alert.properties:
            cards.setdefault(card.listing_id, card)
    return cards


def from_zoopla_alerts(
    alerts: Iterable[ZooplaPropertyAlert],
    fetched: Mapping[str, ZooplaListingFetchResult],
) -> list[Listing]:
    """Convert the listings of the Zoopla alerts, once per listing.

    Args:
        alerts: The alert emails.
        fetched: Outcome of fetching each advert page, by listing ID.
    """
    return [
        from_zoopla(card, fetched.get(listing_id))
        for listing_id, card in unique_cards(alerts).items()
    ]


def from_zoopla(
    card: ZooplaProperty, fetched: ZooplaListingFetchResult | None
) -> Listing:
    """Convert a card of a Zoopla alert email and the listing's advert page.

    Args:
        card: The listing as the alert email shows it.
        fetched: Outcome of fetching the advert page, if it was attempted. If the
            page could not be read, everything the card does not state is unknown.
    """
    if fetched is None or (page := fetched.detail) is None:
        return Listing(
            id=int(card.listing_id),
            source="zoopla",
            display_address=card.address or "",
            property_url=card.url,
            price_gbp=card.price_gbp,
            is_delisted=fetched is not None and fetched.is_delisted,
        )
    return Listing(
        id=int(page.listing_id),
        source="zoopla",
        display_address=page.address or "",
        property_url=page.url,
        price_gbp=page.price_gbp,
        bedrooms=page.bedrooms,
        bathrooms=page.bathrooms,
        photo_count=len(page.image_urls),
        floorplan_count=len(page.floorplan_urls),
        latitude=page.latitude,
        longitude=page.longitude,
        detail_sqm=None
        if page.floor_area_sqft is None
        else page.floor_area_sqft * SQFT_TO_SQM,
        council_tax_band=page.council_tax_band,
        tenure_type=page.tenure,
        description=page.description,
        page_read=True,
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


def from_rightmove_alerts(
    alerts: Iterable[RightmovePropertyAlert],
    fetched: Mapping[str, rightmove.models.PropertyDetailsFetchResult],
) -> list[Listing]:
    """Convert the listings of the Rightmove alerts, once per listing.

    Args:
        alerts: The alert emails.
        fetched: Outcome of fetching each advert page, by listing ID.
    """
    return [
        from_rightmove_email(card, fetched.get(listing_id))
        for listing_id, card in unique_cards(alerts).items()
    ]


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
            "page_read": True,
            "description": details.description,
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
