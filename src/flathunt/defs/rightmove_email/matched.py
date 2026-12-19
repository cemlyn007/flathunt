from collections.abc import Iterator

import dagster as dg

from flathunt.commute.matching import MatchedProperty
from flathunt.defs.resources import SearchCriteriaResource
from flathunt.extraction.models import ExtractedAttributes
from flathunt.listings.final import final_matches
from flathunt.listings.model import Listing

__all__ = ["rightmove_email_matched_properties"]


@dg.asset(group_name="rightmove_email", output_required=False)
def rightmove_email_matched_properties(
    context: dg.AssetExecutionContext,
    search_criteria: SearchCriteriaResource,
    rightmove_email_matched_ids: list[MatchedProperty],
    rightmove_email_candidate_properties: list[Listing],
    rightmove_email_extracted_attributes: dict[str, ExtractedAttributes],
) -> Iterator[dg.Output[list[Listing]] | dg.AssetObservation]:
    """Complete the matched listings and apply the final filters.

    See :func:`flathunt.listings.final.final_matches` for the rules.

    Args:
        context: Dagster execution context.
        search_criteria: The floor-plan, size and below-ground criteria.
        rightmove_email_matched_ids: Listings that passed all upstream filters,
            with their commute durations.
        rightmove_email_candidate_properties: The listings that passed the cheap
            filters.
        rightmove_email_extracted_attributes: Attributes read by Claude, by
            listing ID.

    Yields:
        The listings to notify about, or an observation when there are none so
        that downstream steps are skipped.
    """
    final = final_matches(
        rightmove_email_matched_ids,
        rightmove_email_candidate_properties,
        rightmove_email_extracted_attributes,
        search_criteria,
        context.log,
    )
    metadata = {
        "matched_count": len(rightmove_email_matched_ids),
        "final_count": len(final.listings),
    }
    if not final.listings:
        yield dg.AssetObservation(asset_key=context.asset_key, metadata=metadata)
        return
    yield dg.Output(final.listings, metadata=metadata)
