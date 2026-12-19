from collections.abc import Iterator

import dagster as dg
from shapely.geometry.polygon import Polygon

from flathunt.defs.guards import hold_back_unread
from flathunt.defs.resources import CacheResource, SearchCriteriaResource
from flathunt.listings.filters import filter_candidates
from flathunt.listings.model import Listing
from rightmove.email_models import RightmovePropertyAlert

__all__ = ["rightmove_email_candidate_properties"]


@dg.asset(group_name="rightmove_email", output_required=False)
def rightmove_email_candidate_properties(
    context: dg.AssetExecutionContext,
    search_criteria: SearchCriteriaResource,
    cache: CacheResource,
    rightmove_property_alerts: list[RightmovePropertyAlert],
    rightmove_enriched_properties: list[Listing],
    isochrone_intersection: list[Polygon],
) -> Iterator[dg.Output[list[Listing]] | dg.AssetObservation]:
    """Apply the cheap filters to the listings of the Rightmove alerts.

    See :func:`flathunt.listings.filters.filter_candidates` for the rules. A
    listing whose page could not be read is then held back for a while, see
    :func:`flathunt.defs.guards.hold_back_unread`.

    Args:
        context: Dagster execution context.
        search_criteria: Budget, feature and size criteria.
        cache: Locates the database of held-back listings.
        rightmove_property_alerts: The alert emails, to queue again if needed.
        rightmove_enriched_properties: Alert cards combined with detail pages.
        isochrone_intersection: BNG polygons defining the reachable area.

    Yields:
        The listings kept, or an observation when there are none so that
        downstream steps are skipped.
    """
    candidates, counts = filter_candidates(
        rightmove_enriched_properties,
        search_criteria,
        isochrone_intersection,
        context.log,
    )
    ready = hold_back_unread(
        context,
        cache=cache,
        source="rightmove",
        alerts=rightmove_property_alerts,
        candidates=candidates,
    )
    metadata = {**counts, "held_back_count": len(candidates) - len(ready)}
    if not ready:
        yield dg.AssetObservation(asset_key=context.asset_key, metadata=metadata)
        return
    yield dg.Output(ready, metadata=metadata)
