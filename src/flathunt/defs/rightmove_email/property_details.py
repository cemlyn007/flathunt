import dagster as dg

import rightmove.api
import rightmove.models
from flathunt.defs.guards import details_filled_result
from flathunt.defs.resources import CacheResource, SmtpResource
from flathunt.listings.fill import listing_fill_report
from flathunt.sources.rightmove.convert import from_rightmove_alerts
from flathunt.sources.rightmove.details import fetch_property_details
from rightmove.email_models import RightmovePropertyAlert

__all__ = ["rightmove_details_filled", "rightmove_email_property_details"]


@dg.asset(group_name="rightmove_email", io_manager_key="fs_io_manager")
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


@dg.asset_check(
    asset=rightmove_email_property_details,
    additional_ins={
        "rightmove_property_alerts": dg.AssetIn("rightmove_property_alerts")
    },
)
def rightmove_details_filled(
    context: dg.AssetCheckExecutionContext,
    cache: CacheResource,
    smtp: SmtpResource,
    rightmove_email_property_details: dict[
        str, rightmove.models.PropertyDetailsFetchResult
    ],
    rightmove_property_alerts: list[RightmovePropertyAlert],
) -> dg.AssetCheckResult:
    """Fail when Rightmove detail pages stop yielding their core fields.

    A failure is emailed to the owner.
    """
    return details_filled_result(
        context,
        cache=cache,
        smtp=smtp,
        check_name="rightmove_details_filled",
        report=listing_fill_report(
            from_rightmove_alerts(
                rightmove_property_alerts, rightmove_email_property_details
            )
        ),
    )
