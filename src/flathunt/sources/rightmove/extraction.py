"""What to extract with Claude for a Rightmove listing."""

import rightmove.models
from flathunt.extraction.models import ListingExtractionInput
from flathunt.listings.size import parse_display_size_sqm

__all__ = [
    "rightmove_extraction_input",
    "rightmove_needs_description",
]


def rightmove_needs_description(
    details: rightmove.models.PropertyDetails | None,
) -> bool:
    """Return True if a field the description may state is missing from *details*."""
    if details is None:
        return False
    lc = details.living_costs
    return any(
        v is None
        for v in (
            details.tenure_type,
            details.years_remaining_on_lease,
            lc.annual_service_charge,
            lc.annual_ground_rent,
            lc.council_tax_band,
            details.bedrooms,
            details.bathrooms,
        )
    )


def rightmove_extraction_input(
    listing_id: str,
    fetch_result: rightmove.models.PropertyDetailsFetchResult | None,
    *,
    display_size: str | None = None,
) -> ListingExtractionInput:
    """Describe what to extract for one Rightmove listing.

    Args:
        listing_id: The Rightmove listing ID.
        fetch_result: Outcome of fetching the listing's detail page, if any.
            Nothing is extracted for a listing without details.
        display_size: Size shown in the map search results. The floor plan is
            not read when this can be parsed. Alert emails do not carry it.
    """
    details = fetch_result.details if fetch_result else None
    if details is None:
        return ListingExtractionInput(
            listing_id=listing_id,
            description=None,
            floor_plan_image_urls=[],
            needs_floor_plan=False,
            needs_description=False,
        )
    urls = [fp.url for fp in details.floorplans]
    size_known = (
        details.size_sqm is not None or parse_display_size_sqm(display_size) is not None
    )
    return ListingExtractionInput(
        listing_id=listing_id,
        description=details.description,
        floor_plan_image_urls=urls,
        needs_floor_plan=bool(urls) and not size_known,
        needs_description=bool(details.description)
        and rightmove_needs_description(details),
    )
