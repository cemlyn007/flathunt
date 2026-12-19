from collections.abc import Iterator

import dagster as dg
from shapely.geometry.polygon import Polygon

from flathunt.defs.guards import hold_back_unread
from flathunt.defs.resources import CacheResource, SearchCriteriaResource
from flathunt.listings.filters import filter_candidates
from flathunt.listings.model import Listing
from flathunt.sources.rightmove.convert import from_zoopla_alerts
from zoopla.models import ZooplaListingFetchResult, ZooplaPropertyAlert

__all__ = ["zoopla_candidate_properties"]


@dg.asset(group_name="zoopla", output_required=False)
def zoopla_candidate_properties(
    context: dg.AssetExecutionContext,
    search_criteria: SearchCriteriaResource,
    cache: CacheResource,
    zoopla_property_alerts: list[ZooplaPropertyAlert],
    zoopla_enriched_properties: dict[str, ZooplaListingFetchResult],
    isochrone_intersection: list[Polygon],
) -> Iterator[dg.Output[list[Listing]] | dg.AssetObservation]:
    """Convert the Zoopla listings and apply the cheap filters.

    See :func:`flathunt.listings.filters.filter_candidates` for the rules. A
    listing whose page could not be read is then held back for a while, see
    :func:`flathunt.defs.guards.hold_back_unread`.

    Args:
        context: Dagster execution context.
        search_criteria: Budget, feature and size criteria.
        cache: Locates the database of held-back listings.
        zoopla_property_alerts: The alert emails. A listing whose page could not
            be read is judged on its card alone.
        zoopla_enriched_properties: Outcome of fetching each advert page.
        isochrone_intersection: BNG polygons defining the reachable area.

    Yields:
        The listings kept, or an observation when there are none so that
        downstream steps are skipped.
    """
    candidates, counts = filter_candidates(
        from_zoopla_alerts(zoopla_property_alerts, zoopla_enriched_properties),
        search_criteria,
        isochrone_intersection,
        context.log,
    )
    ready = hold_back_unread(
        context,
        cache=cache,
        source="zoopla",
        alerts=zoopla_property_alerts,
        candidates=candidates,
    )
    metadata = {**counts, "held_back_count": len(candidates) - len(ready)}
    if not ready:
        yield dg.AssetObservation(asset_key=context.asset_key, metadata=metadata)
        return
    yield dg.Output(ready, metadata=metadata)
