"""Which cached tiles the map search uses, and how it filters them."""

import time
from unittest.mock import AsyncMock, MagicMock, patch

from shapely.geometry import box as shapely_box

from flathunt.commute.coords import LatLon
from flathunt.sources.rightmove.map_search import (
    DEFAULT_ACTIVE_PROPERTY_TILE_CACHE_TTL,
    DEFAULT_INACTIVE_PROPERTY_TILE_CACHE_TTL,
    get_property_ids_in_area_cached,
)
from flathunt.storage.cache import ModelCache
from tests.rightmove.payloads import make_property


async def test_get_property_ids_in_area_cached_predicate_on_cache_hit():
    """Predicate must be applied to properties returned from the tile cache."""
    prop_pass = make_property(
        id=10, longitude=-0.13, latitude=51.51, number_of_images=5
    )
    prop_fail = make_property(
        id=11, longitude=-0.13, latitude=51.51, number_of_images=1
    )

    bounding_poly = shapely_box(-0.14, 51.50, -0.12, 51.52)
    tile_coords = [
        LatLon(lat=51.50, lon=-0.14),
        LatLon(lat=51.52, lon=-0.14),
        LatLon(lat=51.52, lon=-0.12),
        LatLon(lat=51.50, lon=-0.12),
        LatLon(lat=51.50, lon=-0.14),
    ]

    # Stub the cache: always return both properties as a cache hit
    cache = MagicMock(spec=ModelCache)
    cache.peek.return_value = ([prop_pass, prop_fail], time.time())

    results = []
    async for batch in get_property_ids_in_area_cached(
        bounding_poly,
        tile_coords,
        "RENT",
        cache,
        predicate=lambda p: (p.number_of_images or 0) > 2,
    ):
        results.extend(batch)

    assert prop_pass in results
    assert prop_fail not in results


async def test_get_property_ids_in_area_cached_refetches_stale_non_empty_tile():
    prop_stale = make_property(id=10, longitude=-0.13, latitude=51.51)
    prop_fresh = make_property(id=12, longitude=-0.13, latitude=51.51)

    bounding_poly = shapely_box(-0.14, 51.50, -0.12, 51.52)
    tile_coords = [
        LatLon(lat=51.50, lon=-0.14),
        LatLon(lat=51.52, lon=-0.14),
        LatLon(lat=51.52, lon=-0.12),
        LatLon(lat=51.50, lon=-0.12),
        LatLon(lat=51.50, lon=-0.14),
    ]

    cache = MagicMock(spec=ModelCache)
    now = 1_000_000.0
    cache.peek.return_value = (
        [prop_stale],
        now - DEFAULT_ACTIVE_PROPERTY_TILE_CACHE_TTL - 1,
    )

    with (
        patch("flathunt.sources.rightmove.map_search.time.time", return_value=now),
        patch(
            "flathunt.sources.rightmove.map_search.get_tiles_covering_polygon",
            return_value=[("tile", tile_coords)],
        ),
        patch(
            "flathunt.sources.rightmove.map_search.get_property_ids_in_area",
            new=AsyncMock(return_value=[prop_fresh]),
        ) as get_property_ids_in_area,
    ):
        results = []
        async for batch in get_property_ids_in_area_cached(
            bounding_poly,
            tile_coords,
            "RENT",
            cache,
        ):
            results.extend(batch)

    assert results == [prop_fresh]
    get_property_ids_in_area.assert_awaited_once()
    cache.upsert.assert_called_once()


async def test_get_property_ids_in_area_cached_keeps_empty_tile_for_longer():
    bounding_poly = shapely_box(-0.14, 51.50, -0.12, 51.52)
    tile_coords = [
        LatLon(lat=51.50, lon=-0.14),
        LatLon(lat=51.52, lon=-0.14),
        LatLon(lat=51.52, lon=-0.12),
        LatLon(lat=51.50, lon=-0.12),
        LatLon(lat=51.50, lon=-0.14),
    ]

    cache = MagicMock(spec=ModelCache)
    now = 1_000_000.0
    cache.peek.return_value = (
        [],
        now - DEFAULT_ACTIVE_PROPERTY_TILE_CACHE_TTL - 1,
    )

    with (
        patch("flathunt.sources.rightmove.map_search.time.time", return_value=now),
        patch(
            "flathunt.sources.rightmove.map_search.get_tiles_covering_polygon",
            return_value=[("tile", tile_coords)],
        ),
        patch(
            "flathunt.sources.rightmove.map_search.get_property_ids_in_area",
            new=AsyncMock(return_value=[]),
        ) as get_property_ids_in_area,
    ):
        results = []
        async for batch in get_property_ids_in_area_cached(
            bounding_poly,
            tile_coords,
            "RENT",
            cache,
            inactive_tile_ttl=DEFAULT_INACTIVE_PROPERTY_TILE_CACHE_TTL,
        ):
            results.extend(batch)

    assert results == []
    get_property_ids_in_area.assert_not_awaited()
    cache.upsert.assert_not_called()
