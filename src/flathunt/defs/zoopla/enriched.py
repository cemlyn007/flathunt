import asyncio
import logging
import random
from pathlib import Path

import dagster as dg

from flathunt.defs.guards import details_filled_result
from flathunt.defs.resources import CacheResource, SmtpResource, ZooplaResource
from flathunt.listings.convert import from_zoopla_alerts, unique_cards
from flathunt.listings.fill import listing_fill_report
from flathunt.property_search import DEFAULT_JOURNEY_CACHE_TTL
from flathunt.storage.cache import ModelCache
from zoopla.client import ListingRemovedError, ZooplaClient
from zoopla.models import (
    ZooplaListingDetail,
    ZooplaListingFetchResult,
    ZooplaPropertyAlert,
)

logger = logging.getLogger(__name__)

__all__ = ["zoopla_details_filled", "zoopla_enriched_properties"]

_DETAIL_CACHE_TTL = DEFAULT_JOURNEY_CACHE_TTL


def _looks_unparsed(detail: ZooplaListingDetail) -> bool:
    # Pages served behind a bot wall or that fail to settle yield a detail with
    # no address and no coordinates. Such a page counts as not read: it says
    # nothing about the listing, not even that it has no photos.
    return (
        detail.latitude is None and detail.longitude is None and detail.address is None
    )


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

    cache_path = Path(cache.data_dir) / "zoopla_detail_cache.db"
    detail_cache: ModelCache[ZooplaListingDetail] = ModelCache(
        ZooplaListingDetail, cache_path, ttl=_DETAIL_CACHE_TTL
    )

    to_fetch = []
    # In the order of the alerts, and empty for a page that is not read below.
    results = {p.listing_id: ZooplaListingFetchResult() for p in properties}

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
            results[prop.listing_id].detail = cached
            context.log.info("Cache hit for listing %s.", prop.listing_id)

    if to_fetch:
        context.log.info(
            "Fetching details for %d listing(s) via Playwright.", len(to_fetch)
        )

        async def _fetch_all() -> None:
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
                    except ListingRemovedError as exc:
                        results[prop.listing_id].is_delisted = True
                        context.log.info(
                            "Listing %s confirmed delisted by Zoopla (%s).",
                            prop.listing_id,
                            exc,
                        )
                        continue
                    except Exception:
                        # One malformed page must not fail the whole run. The
                        # listing goes on with what its email card states.
                        context.log.exception(
                            "Listing %s (%s) raised while fetching/parsing.",
                            prop.listing_id,
                            prop.url,
                        )
                        continue
                    if _looks_unparsed(detail):
                        context.log.warning(
                            "Listing %s returned unparsed after retry (no address/coords).",
                            prop.listing_id,
                        )
                        continue
                    context.log.info(
                        "Listing %s parsed OK (address=%r, coords=(%s, %s)).",
                        prop.listing_id,
                        detail.address,
                        detail.latitude,
                        detail.longitude,
                    )
                    results[prop.listing_id].detail = detail

        asyncio.run(_fetch_all())
        detail_cache.update(
            (prop.listing_id, detail)
            for prop in to_fetch
            if (detail := results[prop.listing_id].detail) is not None
        )

    read = [r.detail for r in results.values() if r.detail is not None]
    delisted_count = sum(r.is_delisted for r in results.values())
    unread_count = len(results) - len(read) - delisted_count
    if unread_count:
        context.log.warning(
            "%d listing(s) have no readable page; using their email cards.",
            unread_count,
        )
    # Listings where the page parsed (address present, so not bot-walled per
    # _looks_unparsed) but coordinate extraction still failed. A non-zero count
    # here points at a parser regression against Zoopla's RSC payload shape.
    missing_coords = [d for d in read if d.latitude is None or d.longitude is None]
    if missing_coords:
        context.log.warning(
            "%d listing(s) parsed but missing coordinates (e.g. %s).",
            len(missing_coords),
            missing_coords[0].listing_id,
        )
    context.log.info("Read the pages of %d Zoopla listing(s).", len(read))
    context.add_output_metadata({
        "alert_count": len(zoopla_property_alerts),
        "total_count": len(read),
        "delisted_count": delisted_count,
        "unread_count": unread_count,
        "cache_hit_count": len(properties) - len(to_fetch),
        "fetched_count": len(to_fetch),
        "missing_coords_count": len(missing_coords),
    })
    return results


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
