import asyncio
import logging
import random
from pathlib import Path

import dagster as dg

from flathunt.cache import ModelCache
from flathunt.defs.guards import details_filled_result
from flathunt.defs.resources import CacheResource, SmtpResource, ZooplaResource
from flathunt.parse_guard import FillReport, evaluate_fill
from flathunt.property_search import DEFAULT_JOURNEY_CACHE_TTL
from zoopla.client import ZooplaClient
from zoopla.models import ZooplaListingDetail, ZooplaProperty, ZooplaPropertyAlert

logger = logging.getLogger(__name__)

__all__ = ["zoopla_details_filled", "zoopla_enriched_properties"]

_DETAIL_CACHE_TTL = DEFAULT_JOURNEY_CACHE_TTL


def _looks_unparsed(detail: ZooplaListingDetail) -> bool:
    # Pages served behind a bot wall or that fail to settle yield a detail with
    # no address and no coordinates. Treat these as transient parse failures.
    return (
        detail.latitude is None and detail.longitude is None and detail.address is None
    )


@dg.asset(group_name="zoopla")
def zoopla_enriched_properties(
    context: dg.AssetExecutionContext,
    cache: CacheResource,
    zoopla: ZooplaResource,
    zoopla_property_alerts: list[ZooplaPropertyAlert],
) -> list[ZooplaListingDetail]:
    deduped_props: dict[str, ZooplaProperty] = {}
    for alert in zoopla_property_alerts:
        for prop in alert.properties:
            deduped_props.setdefault(prop.listing_id, prop)
    properties = list(deduped_props.values())

    if not properties:
        context.log.info("No properties across alerts; skipping detail fetch.")
        return []

    cache_path = Path(cache.data_dir) / "zoopla_detail_cache.db"
    detail_cache: ModelCache[ZooplaListingDetail] = ModelCache(
        ZooplaListingDetail, cache_path, ttl=_DETAIL_CACHE_TTL
    )

    to_fetch = []
    results: dict[str, ZooplaListingDetail] = {}

    for prop in properties:
        try:
            cached = detail_cache.get(prop.listing_id)
        except KeyError:
            to_fetch.append(prop)
            continue
        if _looks_unparsed(cached):
            context.log.warning(
                "Cached detail for listing %s looks unparsed; refetching.",
                prop.listing_id,
            )
            to_fetch.append(prop)
        else:
            results[prop.listing_id] = cached
            context.log.info("Cache hit for listing %s.", prop.listing_id)

    if to_fetch:
        context.log.info(
            "Fetching details for %d listing(s) via Playwright.", len(to_fetch)
        )

        async def _fetch_all() -> list[ZooplaListingDetail]:
            fetched: list[ZooplaListingDetail] = []
            async with ZooplaClient(
                page_load_timeout_ms=zoopla.page_load_timeout_ms,
                data_ready_timeout_ms=zoopla.data_ready_timeout_ms,
            ) as client:
                for i, prop in enumerate(to_fetch):
                    if i > 0:
                        await asyncio.sleep(random.uniform(1.0, 3.0))
                    context.log.info("Fetching %s", prop.url)
                    try:
                        detail = await client.get_listing_detail(prop.url)
                        if _looks_unparsed(detail):
                            backoff = random.uniform(2.0, 5.0)
                            context.log.warning(
                                "Listing %s returned unparsed; retrying after %.1fs.",
                                prop.listing_id,
                                backoff,
                            )
                            await asyncio.sleep(backoff)
                            detail = await client.get_listing_detail(prop.url)
                    except Exception:
                        # One malformed page must not fail the whole run. A
                        # delisted listing can redirect to a search page whose
                        # payload breaks a parser assumption; log it, skip this
                        # listing, and let the next run retry it (it is never
                        # cached, so nothing is lost).
                        context.log.exception(
                            "Listing %s (%s) raised while fetching/parsing; skipping.",
                            prop.listing_id,
                            prop.url,
                        )
                        continue
                    if _looks_unparsed(detail):
                        context.log.warning(
                            "Listing %s returned unparsed after retry (no address/coords).",
                            prop.listing_id,
                        )
                    else:
                        context.log.info(
                            "Listing %s parsed OK (address=%r, coords=(%s, %s)).",
                            prop.listing_id,
                            detail.address,
                            detail.latitude,
                            detail.longitude,
                        )
                    fetched.append(detail)
            return fetched

        fetched_details = asyncio.run(_fetch_all())
        cacheable = [d for d in fetched_details if not _looks_unparsed(d)]
        unparsed_ids = sorted(
            d.listing_id for d in fetched_details if _looks_unparsed(d)
        )
        if unparsed_ids:
            context.log.warning(
                "Skipping cache for %d listing(s) that returned no address or coordinates (e.g. %s).",
                len(unparsed_ids),
                unparsed_ids[0],
            )
        detail_cache.update((d.listing_id, d) for d in cacheable)
        for detail in fetched_details:
            results[detail.listing_id] = detail

    ordered = [results[p.listing_id] for p in properties if p.listing_id in results]
    # Listings where the page parsed (address present, so not bot-walled per
    # _looks_unparsed) but coordinate extraction still failed. A non-zero count
    # here points at a parser regression against Zoopla's RSC payload shape.
    missing_coords = [
        d
        for d in ordered
        if not _looks_unparsed(d) and (d.latitude is None or d.longitude is None)
    ]
    if missing_coords:
        context.log.warning(
            "%d listing(s) parsed but missing coordinates (e.g. %s).",
            len(missing_coords),
            missing_coords[0].listing_id,
        )
    context.log.info("Returning %d enriched Zoopla listing(s).", len(ordered))
    context.add_output_metadata({
        "alert_count": len(zoopla_property_alerts),
        "total_count": len(ordered),
        "cache_hit_count": len(results) - len(to_fetch),
        "fetched_count": len(to_fetch),
        "missing_coords_count": len(missing_coords),
    })
    return ordered


def zoopla_fill_report(
    alerts: list[ZooplaPropertyAlert], details: list[ZooplaListingDetail]
) -> FillReport:
    """Measure how completely the alerts' detail pages were fetched and parsed.

    A listing counts as failed when its page raised, or came back with neither
    an address nor coordinates (a bot wall, or a payload the parser no longer
    understands). Core fields are then measured over the pages that did parse.
    """
    wanted = {prop.listing_id for alert in alerts for prop in alert.properties}
    parsed = [d for d in details if d.listing_id in wanted and not _looks_unparsed(d)]
    return evaluate_fill(
        attempted=len(wanted),
        failed=len(wanted) - len({d.listing_id for d in parsed}),
        missing={
            "address": sum(d.address is None for d in parsed),
            "coordinates": sum(
                d.latitude is None or d.longitude is None for d in parsed
            ),
            "price": sum(d.price_gbp is None for d in parsed),
            "bedrooms": sum(d.bedrooms is None for d in parsed),
            "description": sum(not d.description for d in parsed),
        },
        # Studios and plots are listed without a bedroom count.
        max_missing_share={"bedrooms": 0.5},
    )


@dg.asset_check(
    asset=zoopla_enriched_properties,
    additional_ins={"zoopla_property_alerts": dg.AssetIn("zoopla_property_alerts")},
)
def zoopla_details_filled(
    context: dg.AssetCheckExecutionContext,
    cache: CacheResource,
    smtp: SmtpResource,
    zoopla_enriched_properties: list[ZooplaListingDetail],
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
        report=zoopla_fill_report(zoopla_property_alerts, zoopla_enriched_properties),
    )
