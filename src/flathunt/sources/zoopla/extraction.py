"""What to extract with Claude for a Zoopla listing."""

from flathunt.extraction.models import ListingExtractionInput
from zoopla.models import ZooplaListingDetail

__all__ = ["zoopla_extraction_input"]


def zoopla_extraction_input(detail: ZooplaListingDetail) -> ListingExtractionInput:
    """Describe what to extract for one Zoopla listing whose page was read."""
    return ListingExtractionInput(
        listing_id=detail.listing_id,
        description=detail.description,
        floor_plan_image_urls=detail.floorplan_urls,
        needs_floor_plan=detail.floor_area_sqft is None and bool(detail.floorplan_urls),
        # Zoopla has no structured lease-years field, so any listing with a
        # description is eligible — lease-years alone forces the description call.
        needs_description=detail.description is not None,
    )
