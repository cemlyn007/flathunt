"""Zoopla's alert emails: the site's definition and the fetch of its advert pages."""

import asyncio

import dagster as dg

import zoopla.alert_parser
import zoopla.listing_id
import zoopla.models
from flathunt.defs.alert_pipeline import build_alert_pipeline
from flathunt.defs.alert_stage import AlertSource
from flathunt.defs.resources import CacheResource, ZooplaResource
from flathunt.sources.alert_cards import unique_cards
from flathunt.sources.alert_inbox import RawAlertEmail
from flathunt.sources.zoopla.convert import from_zoopla_alerts
from flathunt.sources.zoopla.details import fetch_listing_details
from flathunt.sources.zoopla.extraction import zoopla_extraction_input
from flathunt.storage.parse_guard import source_fingerprint
from zoopla.models import AlertType, ZooplaListingFetchResult, ZooplaPropertyAlert

__all__ = ["zoopla_enriched_properties", "zoopla_pipeline"]

# Every module the alert-email parser uses, and not the listing-page parser,
# which has no say in how emails are read.
_PARSER_MODULES = (zoopla.alert_parser, zoopla.listing_id, zoopla.models)


def _unreadable_alert(raw_email: RawAlertEmail, error: str) -> ZooplaPropertyAlert:
    return ZooplaPropertyAlert(
        message_id=raw_email.message_id,
        subject=raw_email.subject,
        received_at=raw_email.received_at,
        alert_type=AlertType.NEW_LISTING,
        properties=[],
        parse_error=error,
    )


_SOURCE = AlertSource(
    name="zoopla",
    pipeline="zoopla",
    sender="propertyalerts",
    parse=zoopla.alert_parser.parse_zoopla_alert_email,
    unreadable=_unreadable_alert,
    linked_count=lambda alert: alert.linked_listing_count,
    fingerprint=source_fingerprint(*_PARSER_MODULES),
    convert=from_zoopla_alerts,
    extraction_input=zoopla_extraction_input,
    extraction_cache_prefix="zoopla_",
)


@dg.asset(group_name=_SOURCE.pipeline)
def zoopla_enriched_properties(
    context: dg.AssetExecutionContext,
    cache: CacheResource,
    zoopla: ZooplaResource,
    zoopla_property_alerts: list[ZooplaPropertyAlert],
) -> dict[str, ZooplaListingFetchResult]:
    """Read the advert page of every listing in the alerts, once per listing.

    Pages are cached for 7 days. A page that raised or came back empty gives an
    empty result, and a removed listing is marked as delisted. Neither is cached,
    so a later run that meets the listing tries it again.
    """
    properties = list(unique_cards(zoopla_property_alerts).values())

    if not properties:
        context.log.info("No properties across alerts; skipping detail fetch.")
        return {}

    report = asyncio.run(
        fetch_listing_details(
            properties,
            page_load_timeout_ms=zoopla.page_load_timeout_ms,
            data_ready_timeout_ms=zoopla.data_ready_timeout_ms,
            data_dir=cache.data_dir,
            log=context.log,
        )
    )
    context.add_output_metadata({
        "alert_count": len(zoopla_property_alerts),
        **report.counts(),
    })
    return report.results


zoopla_pipeline = build_alert_pipeline(_SOURCE, pages=zoopla_enriched_properties)
