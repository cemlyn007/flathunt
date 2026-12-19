from collections.abc import Iterator

import dagster as dg

import rightmove.models
from flathunt.commute.journey_cache import open_journey_cache
from flathunt.commute.matching import CommuteCandidate, match_by_commute
from flathunt.defs.resources import CacheResource, QueriesResource, TflResource
from flathunt.models import MatchedProperty


@dg.asset(group_name="rightmove_search", output_required=False)
def matched_property_ids(
    context: dg.AssetExecutionContext,
    queries: QueriesResource,
    tfl_resource: TflResource,
    cache: CacheResource,
    candidate_properties: list[rightmove.models.MapProperty],
) -> Iterator[dg.Output[list[MatchedProperty]] | dg.AssetObservation]:
    """Filter candidate Rightmove search results by TfL commute times.

    See :func:`flathunt.commute.matching.match_by_commute` for the rule.

    Args:
        context: Dagster execution context.
        queries: Commute destinations with time limits.
        tfl_resource: TfL API resource providing the API key.
        cache: Cache resource providing the cache directory path.
        candidate_properties: Listings that passed all cheap filters.

    Yields:
        The listings kept, paired with per-destination durations in minutes, or
        an observation when there are none so that downstream steps are skipped.
    """
    matched = match_by_commute(
        [
            CommuteCandidate(
                prop.id, lon=prop.location.longitude, lat=prop.location.latitude
            )
            for prop in candidate_properties
        ],
        queries.commute_dests(),
        open_journey_cache(cache.data_dir),
        tfl_resource.api_key,
        context.log,
    )
    metadata = {
        "candidate_count": len(candidate_properties),
        "matched_count": len(matched),
    }
    if not matched:
        yield dg.AssetObservation(asset_key=context.asset_key, metadata=metadata)
        return
    yield dg.Output(matched, metadata=metadata)
