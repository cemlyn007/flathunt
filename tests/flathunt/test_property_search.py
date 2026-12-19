import asyncio
import time
from collections.abc import AsyncIterator
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, create_autospec, patch

import pytest
from shapely.geometry import box as shapely_box

import rightmove.api as rm_api
import rightmove.models
from flathunt.commute.coords import CommuteDest, LatLon
from flathunt.filters import (
    filter_by_commute,
    filter_properties_by_budget_and_features,
)
from flathunt.property_search import (
    DEFAULT_ACTIVE_PROPERTY_TILE_CACHE_TTL,
    DEFAULT_INACTIVE_PROPERTY_TILE_CACHE_TTL,
    get_commute_durations,
    get_properties_journey_duration_cached,
    get_property_ids_in_area_cached,
)
from flathunt.search_utils import get_property_ids_in_area
from flathunt.storage.cache import ModelCache

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def make_property(
    *,
    id: int = 1,
    longitude: float = -0.1,
    latitude: float = 51.5,
    property_url: str | None = "/property/123",
    price_amount: int = 2000,
    price_frequency: str = "monthly",
    number_of_images: int = 3,
    number_of_floorplans: int = 1,
    display_size: str | None = None,
) -> rightmove.models.MapProperty:
    return rightmove.models.MapProperty.model_construct(
        id=id,
        location=rightmove.models.Location.model_construct(
            longitude=longitude, latitude=latitude
        ),
        property_url=property_url,
        price=rightmove.models.Price.model_construct(
            amount=price_amount, frequency=price_frequency
        ),
        number_of_images=number_of_images,
        number_of_floorplans=number_of_floorplans,
        display_size=display_size,
        display_address="1 Test Street",
        bedrooms=None,
        bathrooms=None,
    )


# ---------------------------------------------------------------------------
# filter_by_commute
# ---------------------------------------------------------------------------


def test_filter_by_commute_all_pass():
    props = [make_property(id=1), make_property(id=2)]
    durations = [[10, 15], [20, 25]]
    queries = [CommuteDest(-0.1, 51.5, 30), CommuteDest(-0.2, 51.6, 30)]
    result = filter_by_commute(props, durations, queries)
    assert [p for p, _ in result] == props


def test_filter_by_commute_excludes_over_limit():
    prop_ok = make_property(id=1)
    prop_slow = make_property(id=2)
    durations = [[10, 15], [10, 35]]  # prop_slow exceeds second query limit of 30
    queries = [CommuteDest(-0.1, 51.5, 30), CommuteDest(-0.2, 51.6, 30)]
    result = filter_by_commute([prop_ok, prop_slow], durations, queries)
    assert [p for p, _ in result] == [prop_ok]


def test_filter_by_commute_keeps_none_duration():
    """A None (unknown) duration must not cause rejection — keep the property."""
    prop = make_property(id=1)
    durations = [[None, 15]]
    queries = [CommuteDest(-0.1, 51.5, 30), CommuteDest(-0.2, 51.6, 30)]
    result = filter_by_commute([prop], durations, queries)
    assert len(result) == 1
    assert result[0][0] is prop


def test_filter_by_commute_empty_properties():
    result = filter_by_commute([], [], [CommuteDest(-0.1, 51.5, 30)])
    assert result == []


def test_filter_by_commute_returns_durations_alongside_properties():
    prop = make_property(id=1)
    durations = [[10, 20]]
    queries = [CommuteDest(-0.1, 51.5, 30), CommuteDest(-0.2, 51.6, 30)]
    result = filter_by_commute([prop], durations, queries)
    assert len(result) == 1
    returned_prop, returned_durations = result[0]
    assert returned_prop is prop
    assert returned_durations == [10, 20]


def test_filter_by_commute_mismatched_properties_and_durations_raises():
    props = [make_property(id=1), make_property(id=2)]
    durations = [[10, 15]]  # only one entry for two properties
    queries = [CommuteDest(-0.1, 51.5, 30)]
    with pytest.raises(ValueError):
        filter_by_commute(props, durations, queries)


def test_filter_by_commute_mismatched_durations_and_queries_raises():
    prop = make_property(id=1)
    durations = [[10]]  # one duration for two queries
    queries = [CommuteDest(-0.1, 51.5, 30), CommuteDest(-0.2, 51.6, 30)]
    with pytest.raises(ValueError):
        filter_by_commute([prop], durations, queries)


# ---------------------------------------------------------------------------
# get_commute_durations
# ---------------------------------------------------------------------------


def test_get_commute_durations_reshapes_flat_to_2d():
    origins = [(-0.1, 51.5), (-0.2, 51.6)]
    queries = [CommuteDest(-0.3, 51.7, 30), CommuteDest(-0.4, 51.8, 30)]

    # Flat order: origin0->q0, origin0->q1, origin1->q0, origin1->q1
    flat_durations = [10, 20, 30, 40]

    async def mock_gen(*args, **kwargs):  # ruff: ignore[unused-async]
        for i, d in enumerate(flat_durations):
            yield i, d

    with patch(
        "flathunt.property_search.get_properties_journey_duration_cached",
        new=mock_gen,
    ):
        result = asyncio.run(
            get_commute_durations(
                origins, queries, cache=create_autospec(ModelCache), tfl_api_key="key"
            )
        )

    assert result == [[10, 20], [30, 40]]


def test_get_commute_durations_single_origin_single_query():
    origins = [(-0.1, 51.5)]
    queries = [CommuteDest(-0.2, 51.6, 30)]

    async def mock_gen(*args, **kwargs):  # ruff: ignore[unused-async]
        yield 0, 15

    with patch(
        "flathunt.property_search.get_properties_journey_duration_cached",
        new=mock_gen,
    ):
        result = asyncio.run(
            get_commute_durations(
                origins, queries, cache=create_autospec(ModelCache), tfl_api_key="key"
            )
        )

    assert result == [[15]]


def test_get_commute_durations_no_origins():
    async def mock_gen(*args, **kwargs):  # ruff: ignore[unused-async]
        return
        yield  # make it an async generator

    with patch(
        "flathunt.property_search.get_properties_journey_duration_cached",
        new=mock_gen,
    ):
        result = asyncio.run(
            get_commute_durations(
                [],
                [CommuteDest(-0.1, 51.5, 30)],
                cache=create_autospec(ModelCache),
                tfl_api_key="key",
            )
        )

    assert result == []


def test_get_commute_durations_passes_correct_to_froms():
    origins = [(-0.1, 51.5)]
    queries = [CommuteDest(-0.2, 51.6, 30)]

    captured = []

    async def mock_gen(to_froms, cache, tfl_api_key):  # ruff: ignore[unused-async]
        captured.extend(to_froms)
        yield 0, 10

    with patch(
        "flathunt.property_search.get_properties_journey_duration_cached",
        new=mock_gen,
    ):
        asyncio.run(
            get_commute_durations(
                origins, queries, cache=create_autospec(ModelCache), tfl_api_key="key"
            )
        )

    assert captured == [(-0.1, 51.5, -0.2, 51.6)]


# ---------------------------------------------------------------------------
# filter_properties_by_budget_and_features
# ---------------------------------------------------------------------------


def test_filter_budget_rent_in_range():
    prop = make_property(price_amount=2000, price_frequency="monthly")
    result = filter_properties_by_budget_and_features(
        [prop], 1500, 2500, False, False, 0, "RENT"
    )
    assert result == [prop]


def test_filter_budget_rent_below_min_excluded():
    prop = make_property(price_amount=1000, price_frequency="monthly")
    result = filter_properties_by_budget_and_features(
        [prop], 1500, 2500, False, False, 0, "RENT"
    )
    assert result == []


def test_filter_budget_rent_above_max_excluded():
    prop = make_property(price_amount=3000, price_frequency="monthly")
    result = filter_properties_by_budget_and_features(
        [prop], 1500, 2500, False, False, 0, "RENT"
    )
    assert result == []


def test_filter_budget_buy_uses_amount_directly():
    prop = make_property(price_amount=500000, price_frequency="monthly")
    result = filter_properties_by_budget_and_features(
        [prop], 400000, 600000, False, False, 0, "BUY"
    )
    assert result == [prop]


def test_filter_requires_floorplan_when_enabled():
    prop_with = make_property(id=1, number_of_floorplans=1)
    prop_without = make_property(id=2, number_of_floorplans=0)
    result = filter_properties_by_budget_and_features(
        [prop_with, prop_without], 0, 99999, True, False, 0, "RENT"
    )
    assert result == [prop_with]


def test_filter_floorplan_not_required_passes_both():
    prop_with = make_property(id=1, number_of_floorplans=1)
    prop_without = make_property(id=2, number_of_floorplans=0)
    result = filter_properties_by_budget_and_features(
        [prop_with, prop_without], 0, 99999, False, False, 0, "RENT"
    )
    assert result == [prop_with, prop_without]


def test_filter_requires_images_when_enabled():
    prop_with = make_property(id=1, number_of_images=3)
    prop_without = make_property(id=2, number_of_images=1)
    result = filter_properties_by_budget_and_features(
        [prop_with, prop_without], 0, 99999, False, True, 0, "RENT"
    )
    assert result == [prop_with]


def test_filter_rejects_unknown_counts_unlike_the_pipelines():
    prop = make_property().model_copy(
        update={"number_of_images": None, "number_of_floorplans": None}
    )

    def kept(*, has_floorplans: bool, has_images: bool) -> bool:
        return bool(
            filter_properties_by_budget_and_features(
                [prop], 0, 99999, has_floorplans, has_images, 0, "RENT"
            )
        )

    assert kept(has_floorplans=False, has_images=False)
    assert not kept(has_floorplans=True, has_images=False)
    assert not kept(has_floorplans=False, has_images=True)


def test_filter_excludes_property_without_url():
    prop = make_property(property_url=None)  # pyright: ignore[reportArgumentType]
    result = filter_properties_by_budget_and_features(
        [prop], 0, 99999, False, False, 0, "RENT"
    )
    assert result == []


def test_filter_size_sqm_below_minimum_excluded():
    prop = make_property(display_size="45 sqm")
    result = filter_properties_by_budget_and_features(
        [prop], 0, 99999, False, False, 50, "RENT"
    )
    assert result == []


def test_filter_size_sqm_above_minimum_passes():
    prop = make_property(display_size="60 sqm")
    result = filter_properties_by_budget_and_features(
        [prop], 0, 99999, False, False, 50, "RENT"
    )
    assert result == [prop]


def test_filter_size_sqft_converted_and_filtered():
    # 500 sq ft ≈ 46 sqm, below threshold of 50
    prop = make_property(display_size="500 sq. ft.")
    result = filter_properties_by_budget_and_features(
        [prop], 0, 99999, False, False, 50, "RENT"
    )
    assert result == []


def test_filter_no_display_size_passes():
    prop = make_property(display_size=None)
    result = filter_properties_by_budget_and_features(
        [prop], 0, 99999, False, False, 50, "RENT"
    )
    assert result == [prop]


# ---------------------------------------------------------------------------
# get_property_ids_in_area — predicate and early-exit
# ---------------------------------------------------------------------------


def _make_coords():
    """Return a minimal 5-point WGS84 tile polygon."""
    return [
        LatLon(lat=51.50, lon=-0.14),
        LatLon(lat=51.52, lon=-0.14),
        LatLon(lat=51.52, lon=-0.12),
        LatLon(lat=51.50, lon=-0.12),
        LatLon(lat=51.50, lon=-0.14),
    ]


async def test_get_property_ids_in_area_predicate_filters_results():
    """Predicate should exclude properties that do not satisfy it."""
    coords = _make_coords()
    prop_pass = make_property(id=1, number_of_images=5)
    prop_fail = make_property(id=2, number_of_images=1)

    with patch(
        "flathunt.search_utils.rightmove.api.Rightmove.search_incremental",
        new=AsyncMock(return_value=([prop_pass, prop_fail], 2, False)),
    ):
        semaphore = asyncio.Semaphore(1)
        result = await get_property_ids_in_area(
            coords,
            channel="RENT",
            semaphore=semaphore,
            predicate=lambda p: (p.number_of_images or 0) > 2,
        )

    assert result == [prop_pass]


async def test_get_property_ids_in_area_no_predicate_returns_all():
    coords = _make_coords()
    props = [make_property(id=1), make_property(id=2)]

    with patch(
        "flathunt.search_utils.rightmove.api.Rightmove.search_incremental",
        new=AsyncMock(return_value=(props, 2, False)),
    ):
        semaphore = asyncio.Semaphore(1)
        result = await get_property_ids_in_area(
            coords, channel="RENT", semaphore=semaphore
        )

    assert result == props


async def test_get_property_ids_in_area_stopped_early_skips_subdivision():
    """When stopped_early=True the subdivision threshold is not checked."""
    coords = _make_coords()

    # total_count > SEARCH_LIST_MAX_RESULTS but stopped_early → no subdivision
    props = [make_property(id=i) for i in range(5)]

    with patch(
        "flathunt.search_utils.rightmove.api.Rightmove.search_incremental",
        new=AsyncMock(return_value=(props, rm_api.SEARCH_LIST_MAX_RESULTS + 1, True)),
    ):
        semaphore = asyncio.Semaphore(1)
        result = await get_property_ids_in_area(
            coords, channel="RENT", semaphore=semaphore
        )

    assert result == props


# ---------------------------------------------------------------------------
# get_property_ids_in_area_cached — predicate applied to cache hits
# ---------------------------------------------------------------------------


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
        patch("flathunt.property_search.time.time", return_value=now),
        patch(
            "flathunt.property_search.get_tiles_covering_polygon",
            return_value=[("tile", tile_coords)],
        ),
        patch(
            "flathunt.property_search.get_property_ids_in_area",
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
        patch("flathunt.property_search.time.time", return_value=now),
        patch(
            "flathunt.property_search.get_tiles_covering_polygon",
            return_value=[("tile", tile_coords)],
        ),
        patch(
            "flathunt.property_search.get_property_ids_in_area",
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


# ---------------------------------------------------------------------------
# get_properties_journey_duration_cached
# ---------------------------------------------------------------------------


async def test_transient_none_journey_not_cached(tmp_path: Path) -> None:
    """A None duration from a transient TfL error must not be permanently cached.

    Regression test for the bug where cache.update([(key, None)]) was called
    unconditionally. After a transient failure, the next run should re-query TfL
    rather than serving the cached None.
    """
    cache: ModelCache[int | None] = ModelCache(
        int | None, tmp_path / "journey.db", ttl=3600
    )

    lon, lat = -0.1, 51.5
    q_lon, q_lat = -0.13, 51.52
    to_froms = [(lon, lat, q_lon, q_lat)]

    async def collect(
        gen: AsyncIterator[tuple[int, int | None]],
    ) -> dict[int, int | None]:
        return {idx: dur async for idx, dur in gen}

    # First call — TfL is unreachable; fetch_journey_results returns None
    with patch(
        "flathunt.property_search.fetch_journey_results",
        new=AsyncMock(return_value=None),
    ) as mock_fetch_1:
        results_1 = await collect(
            get_properties_journey_duration_cached(to_froms, cache, "api-key")
        )

    assert results_1 == {0: None}
    assert mock_fetch_1.call_count == 1

    # Second call — TfL recovers and returns a valid duration
    with patch(
        "flathunt.property_search.fetch_journey_results",
        new=AsyncMock(return_value=20),
    ) as mock_fetch_2:
        results_2 = await collect(
            get_properties_journey_duration_cached(to_froms, cache, "api-key")
        )

    # BUG (before fix): results_2 == {0: None}  — None was cached, TfL never re-queried
    # PASS (after fix):  results_2 == {0: 20}   — None was not cached, TfL re-queried
    assert results_2 == {0: 20}, (
        f"Expected re-queried duration 20, got {results_2[0]!r}. "
        "None from a transient TfL error was incorrectly cached permanently."
    )
    assert mock_fetch_2.call_count == 1, "TfL was not re-queried after transient None"
