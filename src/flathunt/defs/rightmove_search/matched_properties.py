from collections.abc import Iterator

import dagster as dg

import rightmove.models
from flathunt.commute.matching import MatchedProperty
from flathunt.defs.resources import SearchCriteriaResource
from flathunt.extraction.models import ExtractedAttributes
from flathunt.listings.final import final_matches
from flathunt.listings.model import Listing
from flathunt.sources.rightmove.convert import with_rightmove_details


@dg.asset(
    group_name="rightmove_search", io_manager_key="fs_io_manager", output_required=False
)
def matched_properties(
    context: dg.AssetExecutionContext,
    search_criteria: SearchCriteriaResource,
    matched_property_ids: list[MatchedProperty],
    candidate_properties: list[Listing],
    rightmove_property_details: dict[int, rightmove.models.PropertyDetailsFetchResult],
    extracted_attributes: dict[str, ExtractedAttributes],
) -> Iterator[dg.Output[list[Listing]] | dg.AssetObservation]:
    """Complete the matched listings and apply the final filters.

    See :func:`flathunt.listings.final.final_matches` for the rules.

    Args:
        context: Dagster execution context.
        search_criteria: The floor-plan, size and below-ground criteria.
        matched_property_ids: Listings that passed the commute filter, with
            their durations.
        candidate_properties: The listings that passed the cheap filters.
        rightmove_property_details: Detail pages of the matched listings.
        extracted_attributes: Attributes read by Claude, by listing ID.

    Yields:
        The listings to notify about, or an observation when there are none so
        that downstream steps are skipped.
    """
    final = final_matches(
        matched_property_ids,
        [
            with_rightmove_details(listing, rightmove_property_details.get(listing.id))
            for listing in candidate_properties
        ],
        extracted_attributes,
        search_criteria,
        context.log,
    )
    metadata = {
        "matched_count": len(matched_property_ids),
        "final_count": len(final.listings),
    }
    if not final.listings:
        yield dg.AssetObservation(asset_key=context.asset_key, metadata=metadata)
        return
    yield dg.Output(final.listings, metadata=metadata)
