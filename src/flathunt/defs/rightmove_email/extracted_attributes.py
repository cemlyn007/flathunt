"""Rightmove-email attribute extraction via the shared Anthropic batch layer."""

import dagster as dg

import rightmove.models
from flathunt.commute.matching import MatchedProperty
from flathunt.defs.resources import CacheResource
from flathunt.extraction.batch import extract_attributes
from flathunt.extraction.caches import open_extraction_caches
from flathunt.extraction.models import ExtractedAttributes
from flathunt.sources.rightmove.extraction import rightmove_extraction_input

__all__ = ["rightmove_email_extracted_attributes"]


@dg.asset(group_name="rightmove_email", io_manager_key="fs_io_manager")
async def rightmove_email_extracted_attributes(
    context: dg.AssetExecutionContext,
    cache: CacheResource,
    rightmove_email_matched_ids: list[MatchedProperty],
    rightmove_email_property_details: dict[
        str, rightmove.models.PropertyDetailsFetchResult
    ],
) -> dict[str, ExtractedAttributes]:
    inputs = [
        rightmove_extraction_input(
            str(matched.property_id),
            rightmove_email_property_details.get(str(matched.property_id)),
        )
        for matched in rightmove_email_matched_ids
    ]

    caches = open_extraction_caches(cache.data_dir)
    result = await extract_attributes(
        inputs, caches.floor_plan, caches.description, context
    )
    context.add_output_metadata({
        "matched_count": len(rightmove_email_matched_ids),
        "extracted_count": len(result),
    })
    return result
