"""What to extract with Claude for a Zoopla listing."""

from flathunt.extraction.models import ListingExtractionInput
from zoopla.models import ZooplaListingFetchResult

__all__ = ["zoopla_extraction_input"]


def zoopla_extraction_input(
    listing_id: str, fetch_result: ZooplaListingFetchResult | None
) -> ListingExtractionInput | None:
    """Describe what to extract for one Zoopla listing.

    Args:
        listing_id: The Zoopla listing ID.
        fetch_result: Outcome of fetching the listing's advert page, if any.

    Returns:
        What to extract, or None if the advert page was not read.
    """
    if fetch_result is None or (detail := fetch_result.detail) is None:
        return None
    return ListingExtractionInput(
        listing_id=listing_id,
        description=detail.description,
        floor_plan_image_urls=detail.floorplan_urls,
        needs_floor_plan=detail.floor_area_sqft is None and bool(detail.floorplan_urls),
        # Zoopla has no structured lease-years field, so any listing with a
        # description is eligible — lease-years alone forces the description call.
        needs_description=detail.description is not None,
    )
