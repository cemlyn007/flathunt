"""Set-up of the Anthropic attribute extraction, shared by the pipelines."""

from dataclasses import dataclass
from pathlib import Path

import rightmove.models
from flathunt.anthropic_extraction import (
    DESCRIPTION_CACHE_TTL,
    FLOOR_PLAN_CACHE_TTL,
    ExtractedPropertyInfo,
    FloorPlanResult,
    ListingExtractionInput,
)
from flathunt.models import parse_display_size_sqm
from flathunt.storage.cache import ModelCache

__all__ = [
    "ExtractionCaches",
    "open_extraction_caches",
    "rightmove_extraction_input",
    "rightmove_needs_description",
]


@dataclass(frozen=True)
class ExtractionCaches:
    """Caches of the paid-for extraction results, keyed by listing ID."""

    floor_plan: ModelCache[FloorPlanResult]
    description: ModelCache[ExtractedPropertyInfo]


def open_extraction_caches(
    data_dir: str | Path, *, prefix: str = ""
) -> ExtractionCaches:
    """Open the floor-plan and description caches of one listing site.

    Listing IDs are only unique within a site, so each site needs its own
    ``prefix``. The Rightmove pipelines share the unprefixed files, so that a
    listing that several of them find is extracted once.

    Args:
        data_dir: Directory holding the cache databases.
        prefix: Prepended to the database file names.
    """
    directory = Path(data_dir)
    return ExtractionCaches(
        floor_plan=ModelCache(
            FloorPlanResult,
            directory / f"{prefix}floor_plan_cache.db",
            ttl=FLOOR_PLAN_CACHE_TTL,
        ),
        description=ModelCache(
            ExtractedPropertyInfo,
            directory / f"{prefix}description_cache.db",
            ttl=DESCRIPTION_CACHE_TTL,
        ),
    )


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
