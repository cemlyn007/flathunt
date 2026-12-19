"""Fetching of Zoopla advert pages."""

import asyncio
import logging
import random
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from flathunt.storage.cache import ModelCache
from zoopla.client import ListingRemovedError, ZooplaClient
from zoopla.models import ZooplaListingDetail, ZooplaListingFetchResult, ZooplaProperty

__all__ = ["DetailFetchReport", "fetch_listing_details"]

logger = logging.getLogger(__name__)

_CACHE_FILE = "zoopla_detail_cache.db"
_CACHE_TTL = 7 * 24 * 3600  # 7 days


@dataclass
class DetailFetchReport:
    """Outcome of an advert-page fetch, keyed by listing ID."""

    results: dict[str, ZooplaListingFetchResult]
    total_count: int
    delisted_count: int
    unread_count: int
    cache_hit_count: int
    fetched_count: int
    missing_coords_count: int

    def counts(self) -> dict[str, int]:
        """Return the counts under the names the asset publishes as metadata."""
        return {
            "total_count": self.total_count,
            "delisted_count": self.delisted_count,
            "unread_count": self.unread_count,
            "cache_hit_count": self.cache_hit_count,
            "fetched_count": self.fetched_count,
            "missing_coords_count": self.missing_coords_count,
        }


def _looks_unparsed(detail: ZooplaListingDetail) -> bool:
    # Pages served behind a bot wall or that fail to settle yield a detail with
    # no address and no coordinates. Such a page counts as not read: it says
    # nothing about the listing, not even that it has no photos.
    return (
        detail.latitude is None and detail.longitude is None and detail.address is None
    )


async def fetch_listing_details(
    cards: Sequence[ZooplaProperty],
    *,
    page_load_timeout_ms: int,
    data_ready_timeout_ms: int,
    data_dir: str | Path,
    log: logging.Logger = logger,
) -> DetailFetchReport:
    """Read the advert page of each listing, reusing pages up to 7 days old.

    Pages are fetched one at a time, with a pause between them. A page that
    raised or came back empty gives an empty result, and a removed listing is
    marked as delisted. Neither is cached, so a later run that meets the listing
    tries it again.

    Args:
        cards: The listings as the alert emails show them, once per listing.
        page_load_timeout_ms: How long the browser waits for a page to load.
        data_ready_timeout_ms: How long it then waits for the listing's data.
        data_dir: Directory holding the cache database.
        log: Logger for per-listing progress, e.g. a Dagster run's logger.

    Returns:
        A report with one result per entry of ``cards``, in the same order.
    """
    detail_cache: ModelCache[ZooplaListingDetail] = ModelCache(
        ZooplaListingDetail, Path(data_dir) / _CACHE_FILE, ttl=_CACHE_TTL
    )

    to_fetch = []
    # In the order of the alerts, and empty for a page that is not read below.
    results = {p.listing_id: ZooplaListingFetchResult() for p in cards}

    for prop in cards:
        try:
            cached = detail_cache.get(prop.listing_id)
        except KeyError:
            to_fetch.append(prop)
            continue
        if _looks_unparsed(cached):
            log.warning(
                "Cached detail for listing %s looks unparsed; refetching.",
                prop.listing_id,
            )
            to_fetch.append(prop)
        else:
            results[prop.listing_id].detail = cached
            log.info("Cache hit for listing %s.", prop.listing_id)

    if to_fetch:
        log.info("Fetching details for %d listing(s) via Playwright.", len(to_fetch))

        async with ZooplaClient(
            page_load_timeout_ms=page_load_timeout_ms,
            data_ready_timeout_ms=data_ready_timeout_ms,
        ) as client:
            for i, prop in enumerate(to_fetch):
                if i > 0:
                    await asyncio.sleep(random.uniform(1.0, 3.0))
                log.info("Fetching %s", prop.url)
                try:
                    detail = await client.get_listing_detail(prop.url)
                    if _looks_unparsed(detail):
                        backoff = random.uniform(2.0, 5.0)
                        log.warning(
                            "Listing %s returned unparsed; retrying after %.1fs.",
                            prop.listing_id,
                            backoff,
                        )
                        await asyncio.sleep(backoff)
                        detail = await client.get_listing_detail(prop.url)
                except ListingRemovedError as exc:
                    results[prop.listing_id].is_delisted = True
                    log.info(
                        "Listing %s confirmed delisted by Zoopla (%s).",
                        prop.listing_id,
                        exc,
                    )
                    continue
                except Exception:
                    # One malformed page must not fail the whole run. The
                    # listing goes on with what its email card states.
                    log.exception(
                        "Listing %s (%s) raised while fetching/parsing.",
                        prop.listing_id,
                        prop.url,
                    )
                    continue
                if _looks_unparsed(detail):
                    log.warning(
                        "Listing %s returned unparsed after retry (no address/coords).",
                        prop.listing_id,
                    )
                    continue
                log.info(
                    "Listing %s parsed OK (address=%r, coords=(%s, %s)).",
                    prop.listing_id,
                    detail.address,
                    detail.latitude,
                    detail.longitude,
                )
                results[prop.listing_id].detail = detail

        detail_cache.update(
            (prop.listing_id, detail)
            for prop in to_fetch
            if (detail := results[prop.listing_id].detail) is not None
        )

    read = [r.detail for r in results.values() if r.detail is not None]
    delisted_count = sum(r.is_delisted for r in results.values())
    unread_count = len(results) - len(read) - delisted_count
    if unread_count:
        log.warning(
            "%d listing(s) have no readable page; using their email cards.",
            unread_count,
        )
    # Listings where the page parsed (address present, so not bot-walled per
    # _looks_unparsed) but coordinate extraction still failed. A non-zero count
    # here points at a parser regression against Zoopla's RSC payload shape.
    missing_coords = [d for d in read if d.latitude is None or d.longitude is None]
    if missing_coords:
        log.warning(
            "%d listing(s) parsed but missing coordinates (e.g. %s).",
            len(missing_coords),
            missing_coords[0].listing_id,
        )
    log.info("Read the pages of %d Zoopla listing(s).", len(read))
    return DetailFetchReport(
        results=results,
        total_count=len(read),
        delisted_count=delisted_count,
        unread_count=unread_count,
        cache_hit_count=len(cards) - len(to_fetch),
        fetched_count=len(to_fetch),
        missing_coords_count=len(missing_coords),
    )
