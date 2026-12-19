"""Fetching one area from Rightmove's listing search."""

import asyncio
from unittest.mock import AsyncMock, patch

import rightmove.api as rm_api
from flathunt.commute.coords import LatLon
from flathunt.sources.rightmove.area_search import get_property_ids_in_area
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
