"""Rightmove's alert emails: the site's definition and the fetch of its advert pages."""

import dagster as dg

import rightmove.api
import rightmove.email_models
import rightmove.email_parser
import rightmove.models
from flathunt.defs.alert_pipeline import build_alert_pipeline
from flathunt.defs.alert_stage import AlertSource
from flathunt.defs.resources import CacheResource
from flathunt.listings.model import Listing
from flathunt.sources.alert_inbox import RawAlertEmail
from flathunt.sources.rightmove.convert import from_rightmove_alerts
from flathunt.sources.rightmove.details import fetch_property_details
from flathunt.sources.rightmove.extraction import rightmove_extraction_input
from flathunt.storage.parse_guard import source_fingerprint
from rightmove.email_models import RightmovePropertyAlert

__all__ = [
    "rightmove_email_pipeline",
    "rightmove_email_property_details",
    "rightmove_enriched_properties",
]

# Every module the alert-email parser uses.
_PARSER_MODULES = (rightmove.email_parser, rightmove.email_models)


def _unreadable_alert(raw_email: RawAlertEmail, error: str) -> RightmovePropertyAlert:
    return RightmovePropertyAlert(
        message_id=raw_email.message_id,
        subject=raw_email.subject,
        received_at=raw_email.received_at,
        properties=[],
        parse_error=error,
    )


_SOURCE = AlertSource(
    name="rightmove",
    pipeline="rightmove_email",
    sender="alert.rightmove.co.uk",
    parse=rightmove.email_parser.parse_rightmove_alert_email,
    unreadable=_unreadable_alert,
    linked_count=lambda alert: len(alert.linked_listing_ids),
    fingerprint=source_fingerprint(*_PARSER_MODULES),
    convert=from_rightmove_alerts,
    extraction_input=rightmove_extraction_input,
    # Shared with the Rightmove search, so that a listing both find is only
    # extracted once.
    extraction_cache_prefix="",
)


@dg.asset(group_name=_SOURCE.pipeline, io_manager_key="fs_io_manager")
async def rightmove_email_property_details(
    context: dg.AssetExecutionContext,
    cache: CacheResource,
    rightmove_property_alerts: list[RightmovePropertyAlert],
) -> dict[str, rightmove.models.PropertyDetailsFetchResult]:
    """Fetch the detail page of every listing in the alerts, once per listing.

    Pages are cached for 7 days in a database shared with the Rightmove search
    pipeline, so neither pipeline re-fetches a page the other has seen.
    """
    urls = {
        prop.listing_id: f"/properties/{prop.listing_id}"
        for alert in rightmove_property_alerts
        for prop in alert.properties
    }
    if not urls:
        context.log.info("No properties across alerts; skipping detail fetch.")
    report = await fetch_property_details(
        urls,
        client=rightmove.api.Rightmove(),
        data_dir=cache.data_dir,
        log=context.log,
    )
    context.add_output_metadata({
        "alert_count": len(rightmove_property_alerts),
        "total_count": len(urls),
        **report.counts(),
    })
    return report.results


@dg.asset(group_name=_SOURCE.pipeline)
def rightmove_enriched_properties(
    context: dg.AssetExecutionContext,
    rightmove_property_alerts: list[RightmovePropertyAlert],
    rightmove_email_property_details: dict[
        str, rightmove.models.PropertyDetailsFetchResult
    ],
) -> list[Listing]:
    """Record every listing of the alerts as it was before any filter.

    No other asset reads this. The candidates asset converts the listings itself,
    as it does for every site.
    """
    listings = from_rightmove_alerts(
        rightmove_property_alerts, rightmove_email_property_details
    )
    context.add_output_metadata({
        "alert_count": len(rightmove_property_alerts),
        "total_count": len(listings),
    })
    return listings


rightmove_email_pipeline = build_alert_pipeline(
    _SOURCE,
    pages=rightmove_email_property_details,
    extra_assets=[rightmove_enriched_properties],
)
