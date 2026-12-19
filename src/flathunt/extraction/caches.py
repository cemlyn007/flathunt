"""Caches of the paid-for extraction results."""

from dataclasses import dataclass
from pathlib import Path

from flathunt.extraction.models import ExtractedPropertyInfo, FloorPlanResult
from flathunt.storage.cache import ModelCache

__all__ = ["ExtractionCaches", "open_extraction_caches"]

FLOOR_PLAN_CACHE_TTL = 30 * 24 * 3600  # 30 days
DESCRIPTION_CACHE_TTL = 30 * 24 * 3600  # 30 days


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
