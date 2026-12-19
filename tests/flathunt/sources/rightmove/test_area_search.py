"""Fetching one area from Rightmove's listing search."""

import asyncio
from unittest.mock import AsyncMock, patch

import pytest
from shapely.geometry.polygon import LinearRing

import rightmove.api as rm_api
from flathunt.commute.coords import LatLon
from flathunt.sources.rightmove.area_search import (
    MAX_RIGHTMOVE_POLYLINE_POINTS,
    get_property_ids_in_area,
)
from tests.rightmove.payloads import make_property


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
        "flathunt.sources.rightmove.area_search.rightmove.api.Rightmove.search_incremental",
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
        "flathunt.sources.rightmove.area_search.rightmove.api.Rightmove.search_incremental",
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
        "flathunt.sources.rightmove.area_search.rightmove.api.Rightmove.search_incremental",
        new=AsyncMock(return_value=(props, rm_api.SEARCH_LIST_MAX_RESULTS + 1, True)),
    ):
        semaphore = asyncio.Semaphore(1)
        result = await get_property_ids_in_area(
            coords, channel="RENT", semaphore=semaphore
        )

    assert result == props


@pytest.mark.parametrize("too_many", ["points", "results"])
async def test_get_property_ids_in_area_splits_an_area_over_a_limit(too_many: str):
    """The parts are searched with the same filters and their results merged."""
    coords = _make_coords()
    whole = [([], rm_api.SEARCH_LIST_MAX_RESULTS + 1, False)]
    if too_many == "points":
        ring = LinearRing([(c.lon, c.lat) for c in coords])
        ring = ring.segmentize(ring.length / (MAX_RIGHTMOVE_POLYLINE_POINTS + 10))
        coords = [LatLon(lat=y, lon=x) for x, y in ring.coords]
        whole = []  # refused before any request
    on_border, other = make_property(id=1), make_property(id=2)
    rejected = make_property(id=3, number_of_images=0)
    parts = [([on_border], 1, False), ([on_border, other, rejected], 3, False)]
    parts += [([], 0, False)] * 2

    with patch(
        "flathunt.sources.rightmove.area_search.rightmove.api.Rightmove.search_incremental",
        new=AsyncMock(side_effect=whole + parts),
    ) as search:
        result = await get_property_ids_in_area(
            coords,
            channel="BUY",
            semaphore=asyncio.Semaphore(1),
            min_price=100,
            max_price=200,
            seen_ids=frozenset({9}),
            predicate=lambda p: (p.number_of_images or 0) > 0,
        )

    assert [p.id for p in result] == [1, 2]
    assert search.await_count == len(whole) + len(parts)
    for call in search.await_args_list:
        query = call.args[0]
        assert (query.channel, query.min_price, query.max_price) == ("BUY", 100, 200)
        assert call.kwargs["seen_ids"] == {9}
