"""Fetching of Rightmove detail pages, shared by every Rightmove pipeline."""

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

import httpx

import rightmove.api
import rightmove.models
from flathunt.storage.cache import ModelCache

__all__ = ["DetailFetchReport", "fetch_property_details"]

logger = logging.getLogger(__name__)

# One file for all Rightmove pipelines, so a listing that several of them find
# is fetched once.
_CACHE_FILE = "property_details_cache.db"
_CACHE_TTL = 7 * 24 * 3600  # 7 days
_DELISTED_STATUS_CODES = frozenset({404, 410})


@dataclass
class DetailFetchReport[K: (int, str)]:
    """Outcome of a detail-page fetch, keyed by the caller's listing IDs."""

    results: dict[K, rightmove.models.PropertyDetailsFetchResult] = field(
        default_factory=dict
    )
    cache_hit_count: int = 0
    fetched_count: int = 0
    failed_count: int = 0
    delisted_count: int = 0

    def counts(self) -> dict[str, int]:
        """Return the counts under the names the assets publish as metadata."""
        return {
            "cache_hit_count": self.cache_hit_count,
            "fetched_count": self.fetched_count,
            "failed_count": self.failed_count,
            "delisted_count": self.delisted_count,
        }


async def fetch_property_details[K: (int, str)](
    urls: Mapping[K, str],
    *,
    client: rightmove.api.Rightmove,
    data_dir: str | Path,
    log: logging.Logger = logger,
) -> DetailFetchReport[K]:
    """Fetch the detail page of each listing, reusing pages up to 7 days old.

    Pages are fetched one at a time to keep the load on Rightmove low. Only
    parsed pages are cached. HTTP 404 and 410 mark a listing as delisted; any
    other failure gives an empty result, so that the next run tries again.

    Args:
        urls: URL of each listing's detail page, or just its path, keyed by
            listing ID.
        client: Rightmove client used for pages that are not cached.
        data_dir: Directory holding the cache database.
        log: Logger for per-listing progress, e.g. a Dagster run's logger.

    Returns:
        A report with one result per entry of ``urls``, in the same order.
    """
    report: DetailFetchReport[K] = DetailFetchReport()
    if not urls:
        return report

    cache: ModelCache[rightmove.models.PropertyDetails] = ModelCache(
        rightmove.models.PropertyDetails, Path(data_dir) / _CACHE_FILE, ttl=_CACHE_TTL
    )
    for listing_id, url in urls.items():
        result = rightmove.models.PropertyDetailsFetchResult()
        cache_key = str(listing_id)
        try:
            result.details = cache.get(cache_key)
            report.cache_hit_count += 1
            log.info("Cache hit for listing %s.", listing_id)
        except KeyError:
            try:
                details = await client.get_property_details(url)
                cache.update([(cache_key, details)])
                result.details = details
                report.fetched_count += 1
                log.info("Fetched details for listing %s.", listing_id)
            except Exception as exc:
                if (
                    isinstance(exc, httpx.HTTPStatusError)
                    and exc.response.status_code in _DELISTED_STATUS_CODES
                ):
                    result.is_delisted = True
                    report.delisted_count += 1
                    log.info(
                        "Listing %s confirmed delisted by Rightmove (status=%d).",
                        listing_id,
                        exc.response.status_code,
                    )
                else:
                    report.failed_count += 1
                    log.exception("Failed to fetch details for listing %s.", listing_id)
        report.results[listing_id] = result
    return report
