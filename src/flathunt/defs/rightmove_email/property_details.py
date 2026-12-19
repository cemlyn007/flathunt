import dagster as dg

import rightmove.api
import rightmove.models
from flathunt.defs.guards import details_filled_result
from flathunt.defs.resources import CacheResource, SmtpResource
from flathunt.listings.rightmove_details import fetch_property_details
from flathunt.parse_guard import FillReport, evaluate_fill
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


def rightmove_fill_report(
    alerts: list[RightmovePropertyAlert],
    results: dict[str, rightmove.models.PropertyDetailsFetchResult],
) -> FillReport:
    """Measure how completely the alerts' detail pages were fetched and parsed.

    Listings Rightmove confirmed as delisted are left out: there is no page to
    parse. A listing counts as failed when its page could not be fetched or
    validated. Core fields are then measured over the listings that did
    parse; address and price come from the alert email's card, the rest from
    the detail page.
    """
    cards = {prop.listing_id: prop for alert in alerts for prop in alert.properties}
    live = {
        listing_id: result
        for listing_id, result in results.items()
        if not result.is_delisted
    }
    parsed = {
        listing_id: result.details
        for listing_id, result in live.items()
        if result.details is not None
    }
    parsed_cards = [cards[listing_id] for listing_id in parsed if listing_id in cards]
    return evaluate_fill(
        attempted=len(live),
        failed=len(live) - len(parsed),
        missing={
            "address": sum(not card.address for card in parsed_cards),
            "price": sum(card.price_gbp is None for card in parsed_cards),
            "coordinates": sum(d.location is None for d in parsed.values()),
            "bedrooms": sum(d.bedrooms is None for d in parsed.values()),
            "description": sum(not d.description for d in parsed.values()),
        },
        # Studios and plots are listed without a bedroom count.
        max_missing_share={"bedrooms": 0.5},
    )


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
        report=rightmove_fill_report(
            rightmove_property_alerts, rightmove_email_property_details
        ),
    )
