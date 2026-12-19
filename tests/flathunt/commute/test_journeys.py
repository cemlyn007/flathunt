"""Journey durations from TfL and which of them are cached."""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from unittest.mock import AsyncMock, create_autospec, patch

from flathunt.commute.coords import CommuteDest
from flathunt.commute.journeys import (
    get_commute_durations,
    get_properties_journey_duration_cached,
)
from flathunt.storage.cache import ModelCache


def test_get_commute_durations_reshapes_flat_to_2d():
    origins = [(-0.1, 51.5), (-0.2, 51.6)]
    queries = [CommuteDest(-0.3, 51.7, 30), CommuteDest(-0.4, 51.8, 30)]

    # Flat order: origin0->q0, origin0->q1, origin1->q0, origin1->q1
    flat_durations = [10, 20, 30, 40]

    async def mock_gen(*args, **kwargs):  # ruff: ignore[unused-async]
        for i, d in enumerate(flat_durations):
            yield i, d

    with patch(
        "flathunt.commute.journeys.get_properties_journey_duration_cached",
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
        "flathunt.commute.journeys.get_properties_journey_duration_cached",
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
        "flathunt.commute.journeys.get_properties_journey_duration_cached",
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
        "flathunt.commute.journeys.get_properties_journey_duration_cached",
        new=mock_gen,
    ):
        asyncio.run(
            get_commute_durations(
                origins, queries, cache=create_autospec(ModelCache), tfl_api_key="key"
            )
        )

    assert captured == [(-0.1, 51.5, -0.2, 51.6)]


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
        "flathunt.commute.journeys.fetch_journey_results",
        new=AsyncMock(return_value=None),
    ) as mock_fetch_1:
        results_1 = await collect(
            get_properties_journey_duration_cached(to_froms, cache, "api-key")
        )

    assert results_1 == {0: None}
    assert mock_fetch_1.call_count == 1

    # Second call — TfL recovers and returns a valid duration
    with patch(
        "flathunt.commute.journeys.fetch_journey_results",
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
