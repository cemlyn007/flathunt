"""Rightmove-search attribute extraction via the shared Anthropic batch layer."""

import dagster as dg

import rightmove.models
from flathunt.commute.matching import MatchedProperty
from flathunt.defs.resources import CacheResource
from flathunt.extraction.batch import extract_attributes
from flathunt.extraction.caches import open_extraction_caches
from flathunt.extraction.models import ExtractedAttributes
from flathunt.listings.model import Listing
from flathunt.sources.rightmove.extraction import rightmove_extraction_input

__all__ = ["extracted_attributes"]


@dg.asset(group_name="rightmove_search", io_manager_key="fs_io_manager")
async def extracted_attributes(
    context: dg.AssetExecutionContext,
    cache: CacheResource,
    matched_property_ids: list[MatchedProperty],
    candidate_properties: list[Listing],
    rightmove_property_details: dict[int, rightmove.models.PropertyDetailsFetchResult],
) -> dict[str, ExtractedAttributes]:
    props_by_id = {p.id: p for p in candidate_properties}
    inputs = [
        extraction_input
        for matched in matched_property_ids
        if (prop := props_by_id.get(matched.property_id)) is not None
        and (
            extraction_input := rightmove_extraction_input(
                str(prop.id),
                rightmove_property_details.get(prop.id),
                display_size=prop.display_size,
            )
        )
        is not None
    ]

    caches = open_extraction_caches(cache.data_dir)
    result = await extract_attributes(
        inputs, caches.floor_plan, caches.description, context
    )
    context.add_output_metadata({
        "matched_count": len(matched_property_ids),
        "extracted_count": len(result),
    })
    return result
