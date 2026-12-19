from collections.abc import Iterator

import dagster as dg

from flathunt.commute.journey_cache import open_journey_cache
from flathunt.commute.matching import CommuteCandidate, match_by_commute
from flathunt.defs.resources import CacheResource, QueriesResource, TflResource
from flathunt.models import MatchedProperty
from zoopla.models import ZooplaListingDetail


@dg.asset(group_name="zoopla", output_required=False)
def zoopla_matched_ids(
    context: dg.AssetExecutionContext,
    queries: QueriesResource,
    tfl_resource: TflResource,
    cache: CacheResource,
    zoopla_candidate_properties: list[ZooplaListingDetail],
) -> Iterator[dg.Output[list[MatchedProperty]] | dg.AssetObservation]:
    """Filter candidate Zoopla listings by TfL commute times.

    See :func:`flathunt.commute.matching.match_by_commute` for the rule.

    Args:
        context: Dagster execution context.
        queries: Commute destinations with time limits.
        tfl_resource: TfL API resource providing the API key.
        cache: Cache resource providing the cache directory path.
        zoopla_candidate_properties: Listings that passed all cheap filters.

    Yields:
        The listings kept, paired with per-destination durations in minutes, or
        an observation when there are none so that downstream steps are skipped.
    """
    matched = match_by_commute(
        [
            CommuteCandidate(int(d.listing_id), lon=d.longitude, lat=d.latitude)
            for d in zoopla_candidate_properties
        ],
        queries.commute_dests(),
        open_journey_cache(cache.data_dir),
        tfl_resource.api_key,
        context.log,
    )
    metadata = {
        "candidate_count": len(zoopla_candidate_properties),
        "matched_count": len(matched),
    }
    if not matched:
        yield dg.AssetObservation(asset_key=context.asset_key, metadata=metadata)
        return
    yield dg.Output(matched, metadata=metadata)
