from collections.abc import Iterator

import dagster as dg

from flathunt.anthropic_extraction import ExtractedAttributes
from flathunt.defs.resources import SearchCriteriaResource
from flathunt.listings.convert import from_zoopla
from flathunt.listings.final import final_matches
from flathunt.listings.model import Listing
from flathunt.models import MatchedProperty
from zoopla.models import ZooplaListingDetail

__all__ = ["zoopla_matched_properties"]


@dg.asset(group_name="zoopla", output_required=False)
def zoopla_matched_properties(
    context: dg.AssetExecutionContext,
    search_criteria: SearchCriteriaResource,
    zoopla_matched_ids: list[MatchedProperty],
    zoopla_candidate_properties: list[ZooplaListingDetail],
    zoopla_extracted_attributes: dict[str, ExtractedAttributes],
) -> Iterator[dg.Output[list[Listing]] | dg.AssetObservation]:
    """Complete the matched Zoopla listings and apply the final filters.

    See :func:`flathunt.listings.final.final_matches` for the rules.

    Args:
        context: Dagster execution context.
        search_criteria: The size and below-ground criteria.
        zoopla_matched_ids: Listings that passed all upstream filters, with
            their commute durations.
        zoopla_candidate_properties: The listings that passed the cheap filters.
        zoopla_extracted_attributes: Attributes read by Claude, by listing ID.

    Yields:
        The listings to notify about, or an observation when there are none so
        that downstream steps are skipped.
    """
    final = final_matches(
        zoopla_matched_ids,
        map(from_zoopla, zoopla_candidate_properties),
        zoopla_extracted_attributes,
        search_criteria,
        context.log,
    )
    metadata = {
        "total_count": final.merged_count,
        "matched_count": len(final.listings),
    }
    if not final.listings:
        yield dg.AssetObservation(asset_key=context.asset_key, metadata=metadata)
        return
    yield dg.Output(final.listings, metadata=metadata)
