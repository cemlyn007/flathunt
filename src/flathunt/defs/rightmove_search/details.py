import asyncio

import dagster as dg

import rightmove.api
import rightmove.models
from flathunt.commute.matching import MatchedProperty
from flathunt.defs.resources import CacheResource
from flathunt.listings.model import Listing
from flathunt.listings.rightmove_details import fetch_property_details


@dg.asset(group_name="rightmove_search")
def rightmove_property_details(
    context: dg.AssetExecutionContext,
    cache: CacheResource,
    matched_property_ids: list[MatchedProperty],
    candidate_properties: list[Listing],
) -> dict[int, rightmove.models.PropertyDetailsFetchResult]:
    """Fetch Rightmove property detail pages for all matched properties.

    Pages are cached for 7 days in a database shared with the Rightmove email
    pipeline, so neither pipeline re-fetches a page the other has seen.

    Args:
        context: Dagster asset execution context, used for progress logging.
        cache: CacheResource providing cache directory.
        matched_property_ids: Properties that passed the commute filter.
        candidate_properties: The listings that passed the cheap filters.

    Returns:
        A mapping from property ID to a :class:`rightmove.models.PropertyDetailsFetchResult`,
        whose ``details`` is ``None`` when the detail page could not be fetched
        and whose ``is_delisted`` is ``True`` only when Rightmove confirmed the
        listing no longer exists (HTTP 404/410).
    """
    matched_ids = [m.property_id for m in matched_property_ids]
    url_by_id = {
        p.id: p.property_url for p in candidate_properties if p.property_url is not None
    }
    report = asyncio.run(
        fetch_property_details(
            {i: url_by_id[i] for i in matched_ids if i in url_by_id},
            client=rightmove.api.Rightmove(),
            data_dir=cache.data_dir,
        )
    )
    context.add_output_metadata({"total_count": len(matched_ids), **report.counts()})
    # A matched property that is not among the candidates has no URL to fetch.
    return {
        i: report.results.get(i, rightmove.models.PropertyDetailsFetchResult())
        for i in matched_ids
    }
