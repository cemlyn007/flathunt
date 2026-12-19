"""Zoopla attribute extraction via the shared Anthropic batch layer."""

import dagster as dg

from flathunt.commute.matching import MatchedProperty
from flathunt.defs.resources import CacheResource
from flathunt.extraction.batch import extract_attributes
from flathunt.extraction.caches import open_extraction_caches
from flathunt.extraction.models import ExtractedAttributes, ListingExtractionInput
from zoopla.models import ZooplaListingFetchResult

__all__ = ["zoopla_extracted_attributes"]


@dg.asset(group_name="zoopla", io_manager_key="fs_io_manager")
async def zoopla_extracted_attributes(
    context: dg.AssetExecutionContext,
    cache: CacheResource,
    zoopla_matched_ids: list[MatchedProperty],
    zoopla_enriched_properties: dict[str, ZooplaListingFetchResult],
) -> dict[str, ExtractedAttributes]:
    caches = open_extraction_caches(cache.data_dir, prefix="zoopla_")

    inputs: list[ListingExtractionInput] = []
    for matched in zoopla_matched_ids:
        fetched = zoopla_enriched_properties.get(str(matched.property_id))
        if fetched is None or (detail := fetched.detail) is None:
            continue
        inputs.append(
            ListingExtractionInput(
                listing_id=detail.listing_id,
                description=detail.description,
                floor_plan_image_urls=detail.floorplan_urls,
                needs_floor_plan=detail.floor_area_sqft is None
                and bool(detail.floorplan_urls),
                # Zoopla has no structured lease-years field, so any listing with a
                # description is eligible — lease-years alone forces the description call.
                needs_description=detail.description is not None,
            )
        )

    result = await extract_attributes(
        inputs, caches.floor_plan, caches.description, context
    )
    context.add_output_metadata({
        "matched_count": len(zoopla_matched_ids),
        "extracted_count": len(result),
    })
    return result
