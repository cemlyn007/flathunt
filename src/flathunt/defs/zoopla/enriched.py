import asyncio

import dagster as dg

from flathunt.defs.guards import details_filled_result
from flathunt.defs.resources import CacheResource, SmtpResource, ZooplaResource
from flathunt.listings.fill import listing_fill_report
from flathunt.sources.alert_cards import unique_cards
from flathunt.sources.zoopla.convert import from_zoopla_alerts
from flathunt.sources.zoopla.details import fetch_listing_details
from zoopla.models import ZooplaListingFetchResult, ZooplaPropertyAlert

__all__ = ["zoopla_details_filled", "zoopla_enriched_properties"]


@dg.asset(group_name="zoopla")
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


@dg.asset_check(
    asset=zoopla_enriched_properties,
    additional_ins={"zoopla_property_alerts": dg.AssetIn("zoopla_property_alerts")},
)
def zoopla_details_filled(
    context: dg.AssetCheckExecutionContext,
    cache: CacheResource,
    smtp: SmtpResource,
    zoopla_enriched_properties: dict[str, ZooplaListingFetchResult],
    zoopla_property_alerts: list[ZooplaPropertyAlert],
) -> dg.AssetCheckResult:
    """Fail when Zoopla detail pages stop yielding their core fields.

    Zoopla changes its listing pages without notice, and a page the parser no
    longer understands still produces a listing, only an empty one. A failure
    is emailed to the owner.
    """
    return details_filled_result(
        context,
        cache=cache,
        smtp=smtp,
        check_name="zoopla_details_filled",
        report=listing_fill_report(
            from_zoopla_alerts(zoopla_property_alerts, zoopla_enriched_properties)
        ),
    )
