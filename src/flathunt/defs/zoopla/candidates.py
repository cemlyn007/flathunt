from collections.abc import Iterator

import dagster as dg
from shapely.geometry.polygon import Polygon

from flathunt.defs.resources import SearchCriteriaResource
from flathunt.listings.convert import from_zoopla
from flathunt.listings.filters import filter_candidates
from flathunt.listings.model import Listing
from zoopla.models import ZooplaListingDetail

__all__ = ["zoopla_candidate_properties"]

# Counts of filters that cannot exclude a Zoopla listing: a delisted page is not
# recognised, and ``from_zoopla`` leaves the floor-plan count unknown.
_UNUSED_COUNTS = frozenset({"after_delisted", "after_floorplans"})


@dg.asset(group_name="zoopla", output_required=False)
def zoopla_candidate_properties(
    context: dg.AssetExecutionContext,
    search_criteria: SearchCriteriaResource,
    zoopla_enriched_properties: list[ZooplaListingDetail],
    isochrone_intersection: list[Polygon],
) -> Iterator[dg.Output[list[Listing]] | dg.AssetObservation]:
    """Convert the Zoopla listings and apply the cheap filters.

    See :func:`flathunt.listings.filters.filter_candidates` for the rules.

    Args:
        context: Dagster execution context.
        search_criteria: Budget, feature and size criteria.
        zoopla_enriched_properties: The parsed detail pages.
        isochrone_intersection: BNG polygons defining the reachable area.

    Yields:
        The listings kept, or an observation when there are none so that
        downstream steps are skipped.
    """
    candidates, counts = filter_candidates(
        list(map(from_zoopla, zoopla_enriched_properties)),
        search_criteria,
        isochrone_intersection,
        context.log,
    )
    metadata = {k: v for k, v in counts.items() if k not in _UNUSED_COUNTS}
    if not candidates:
        yield dg.AssetObservation(asset_key=context.asset_key, metadata=metadata)
        return
    yield dg.Output(candidates, metadata=metadata)
