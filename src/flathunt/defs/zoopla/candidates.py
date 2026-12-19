from collections.abc import Iterator

import dagster as dg
from shapely.geometry.polygon import Polygon

from flathunt.defs.resources import SearchCriteriaResource
from flathunt.listings.convert import from_zoopla, unique_cards
from flathunt.listings.filters import filter_candidates
from flathunt.listings.model import Listing
from zoopla.models import ZooplaListingDetail, ZooplaPropertyAlert

__all__ = ["zoopla_candidate_properties"]


@dg.asset(group_name="zoopla", output_required=False)
def zoopla_candidate_properties(
    context: dg.AssetExecutionContext,
    search_criteria: SearchCriteriaResource,
    zoopla_property_alerts: list[ZooplaPropertyAlert],
    zoopla_enriched_properties: list[ZooplaListingDetail],
    isochrone_intersection: list[Polygon],
) -> Iterator[dg.Output[list[Listing]] | dg.AssetObservation]:
    """Convert the Zoopla listings and apply the cheap filters.

    See :func:`flathunt.listings.filters.filter_candidates` for the rules.

    Args:
        context: Dagster execution context.
        search_criteria: Budget, feature and size criteria.
        zoopla_property_alerts: The alert emails. A listing whose page could not
            be read is judged on its card alone.
        zoopla_enriched_properties: The advert pages that could be read.
        isochrone_intersection: BNG polygons defining the reachable area.

    Yields:
        The listings kept, or an observation when there are none so that
        downstream steps are skipped.
    """
    pages = {page.listing_id: page for page in zoopla_enriched_properties}
    candidates, counts = filter_candidates(
        [
            from_zoopla(card, pages.get(listing_id))
            for listing_id, card in unique_cards(zoopla_property_alerts).items()
        ],
        search_criteria,
        isochrone_intersection,
        context.log,
    )
    if not candidates:
        yield dg.AssetObservation(asset_key=context.asset_key, metadata=counts)
        return
    yield dg.Output(candidates, metadata=counts)
