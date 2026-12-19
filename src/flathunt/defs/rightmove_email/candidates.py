from collections.abc import Iterator

import dagster as dg
from shapely.geometry.polygon import Polygon

from flathunt.defs.resources import SearchCriteriaResource
from flathunt.listings.filters import filter_candidates
from flathunt.listings.model import Listing

__all__ = ["rightmove_email_candidate_properties"]


@dg.asset(group_name="rightmove_email", output_required=False)
def rightmove_email_candidate_properties(
    context: dg.AssetExecutionContext,
    search_criteria: SearchCriteriaResource,
    rightmove_enriched_properties: list[Listing],
    isochrone_intersection: list[Polygon],
) -> Iterator[dg.Output[list[Listing]] | dg.AssetObservation]:
    """Apply the cheap filters to the listings of the Rightmove alerts.

    See :func:`flathunt.listings.filters.filter_candidates` for the rules.

    Args:
        context: Dagster execution context.
        search_criteria: Budget, feature and size criteria.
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
    if not candidates:
        yield dg.AssetObservation(asset_key=context.asset_key, metadata=counts)
        return
    yield dg.Output(candidates, metadata=counts)
