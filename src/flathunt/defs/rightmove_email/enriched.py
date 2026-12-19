import dagster as dg

import rightmove.models
from flathunt.listings.convert import from_rightmove_email, unique_cards
from flathunt.listings.model import Listing
from rightmove.email_models import RightmovePropertyAlert

__all__ = ["rightmove_enriched_properties"]


@dg.asset(group_name="rightmove_email")
def rightmove_enriched_properties(
    context: dg.AssetExecutionContext,
    rightmove_property_alerts: list[RightmovePropertyAlert],
    rightmove_email_property_details: dict[
        str, rightmove.models.PropertyDetailsFetchResult
    ],
) -> list[Listing]:
    """Combine each listing's alert card with its detail page, once per listing."""
    listings = [
        from_rightmove_email(card, rightmove_email_property_details.get(listing_id))
        for listing_id, card in unique_cards(rightmove_property_alerts).items()
    ]
    context.add_output_metadata({
        "alert_count": len(rightmove_property_alerts),
        "total_count": len(listings),
    })
    context.log.info("Returning %d enriched Rightmove listing(s).", len(listings))
    return listings
