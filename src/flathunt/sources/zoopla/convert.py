"""Build the common listing model from Zoopla's own data.

A site's converter only states what the site lets us know about a listing. What to
do with that knowledge is decided for all sites in ``flathunt.listings.filters``.
"""

from collections.abc import Iterable, Mapping

from flathunt.listings.model import Listing
from flathunt.listings.size import SQFT_TO_SQM
from flathunt.sources.alert_cards import unique_cards
from zoopla.models import ZooplaListingFetchResult, ZooplaProperty, ZooplaPropertyAlert

__all__ = ["from_zoopla", "from_zoopla_alerts"]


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
