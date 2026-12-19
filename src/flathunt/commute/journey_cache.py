"""The on-disk cache of TfL journey durations."""

from pathlib import Path

from flathunt.property_search import DEFAULT_JOURNEY_CACHE_TTL
from flathunt.storage.cache import ModelCache

# Changing this name abandons every cached journey in existing deployments.
JOURNEY_CACHE_FILENAME = "journey_cache.db"


def open_journey_cache(data_dir: str | Path) -> ModelCache[int | None]:
    """Open the journey-duration cache, creating it if it does not exist.

    Args:
        data_dir: Directory holding the pipeline's cache files.

    Returns:
        A cache of journey durations in minutes.
    """
    return ModelCache(
        int | None,
        Path(data_dir) / JOURNEY_CACHE_FILENAME,
        ttl=DEFAULT_JOURNEY_CACHE_TTL,
    )
