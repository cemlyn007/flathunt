import dagster as dg

import rightmove.models
from flathunt.listings.model import Listing
from flathunt.sources.rightmove.convert import from_rightmove_alerts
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
    listings = from_rightmove_alerts(
        rightmove_property_alerts, rightmove_email_property_details
    )
    context.add_output_metadata({
        "alert_count": len(rightmove_property_alerts),
        "total_count": len(listings),
    })
    context.log.info("Returning %d enriched Rightmove listing(s).", len(listings))
    return listings
