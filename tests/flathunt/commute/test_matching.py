"""Tests for the shared commute-matching function.

The TfL request (``fetch_journey_results``) is replaced; the cache is real.
"""

import logging
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from flathunt.commute.coords import CommuteDest
from flathunt.commute.journey_cache import open_journey_cache
from flathunt.commute.matching import MatchedProperty, match_by_commute
from flathunt.listings.model import Listing
from flathunt.storage.cache import ModelCache

BANK = CommuteDest(lon=-0.09, lat=51.51, max_duration=30)
SOHO = CommuteDest(lon=-0.13, lat=51.52, max_duration=40)

log = logging.getLogger("test_matching")


@pytest.fixture
def journey_cache(tmp_path: Path) -> ModelCache[int | None]:
    return open_journey_cache(tmp_path)


@pytest.fixture
def fetch() -> Iterator[AsyncMock]:
    """Replace the TfL request; set ``side_effect`` to choose the durations."""
    with patch(
        "flathunt.commute.journeys.fetch_journey_results", new_callable=AsyncMock
    ) as mock:
        yield mock


def _listing(listing_id: int, lon: float | None, lat: float | None) -> Listing:
    return Listing(
        id=listing_id,
        source="rightmove",
        display_address="1 Test Street",
        longitude=lon,
        latitude=lat,
    )


def _match(
    candidates: list[Listing],
    dests: list[CommuteDest],
    cache: ModelCache[int | None],
) -> list[MatchedProperty]:
    return match_by_commute(candidates, dests, cache, "api-key", log)


def test_pairs_each_duration_with_its_listing_and_destination(
    journey_cache: ModelCache[int | None], fetch: AsyncMock
) -> None:
    durations = {
        (-0.1, 51.1, -0.09, 51.51): 11,
        (-0.1, 51.1, -0.13, 51.52): 12,
        (-0.2, 51.2, -0.09, 51.51): 21,
        (-0.2, 51.2, -0.13, 51.52): 22,
    }
    fetch.side_effect = lambda _client, *journey: durations[journey]

    result = _match(
        [_listing(1, -0.1, 51.1), _listing(2, -0.2, 51.2)],
        [BANK, SOHO],
        journey_cache,
    )

    assert result == [
        MatchedProperty(property_id=1, commute_durations=[11, 12]),
        MatchedProperty(property_id=2, commute_durations=[21, 22]),
    ]


@pytest.mark.parametrize(
    ("duration", "kept"), [(29, True), (30, True), (31, False), (None, True)]
)
def test_rejects_only_a_known_duration_over_the_limit(
    journey_cache: ModelCache[int | None],
    fetch: AsyncMock,
    duration: int | None,
    kept: bool,
) -> None:
    fetch.return_value = duration

    result = _match([_listing(1, -0.1, 51.1)], [BANK], journey_cache)

    expected = [MatchedProperty(property_id=1, commute_durations=[duration])]
    assert result == (expected if kept else [])


def test_logs_why_a_listing_was_rejected(
    journey_cache: ModelCache[int | None],
    fetch: AsyncMock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fetch.return_value = 31

    with caplog.at_level(logging.INFO, logger=log.name):
        _match([_listing(1, -0.1, 51.1)], [BANK], journey_cache)

    assert "Listing 1 failed commute filter (durations=[31])." in caplog.messages


def test_listing_without_coordinates_is_kept_and_not_looked_up(
    journey_cache: ModelCache[int | None], fetch: AsyncMock
) -> None:
    result = _match(
        [_listing(1, None, 51.1), _listing(2, -0.2, None)],
        [BANK],
        journey_cache,
    )

    assert result == [
        MatchedProperty(property_id=1, commute_durations=[]),
        MatchedProperty(property_id=2, commute_durations=[]),
    ]
    fetch.assert_not_awaited()


def test_zero_is_a_coordinate(
    journey_cache: ModelCache[int | None], fetch: AsyncMock
) -> None:
    """Longitude 0 runs through London, so it must not read as missing."""
    fetch.return_value = 45

    assert _match([_listing(1, 0.0, 51.1)], [BANK], journey_cache) == []


def test_no_destinations_keeps_everything_in_order(
    journey_cache: ModelCache[int | None], fetch: AsyncMock
) -> None:
    result = _match(
        [_listing(1, -0.1, 51.1), _listing(2, None, None)],
        [],
        journey_cache,
    )

    assert result == [
        MatchedProperty(property_id=1, commute_durations=[]),
        MatchedProperty(property_id=2, commute_durations=[]),
    ]
    fetch.assert_not_awaited()


def test_no_candidates_matches_nothing(
    journey_cache: ModelCache[int | None], fetch: AsyncMock
) -> None:
    assert _match([], [BANK], journey_cache) == []
    fetch.assert_not_awaited()


def test_second_run_uses_the_cache(tmp_path: Path, fetch: AsyncMock) -> None:
    fetch.return_value = 20
    candidates = [_listing(1, -0.1, 51.1)]

    first = _match(candidates, [BANK], open_journey_cache(tmp_path))
    second = _match(candidates, [BANK], open_journey_cache(tmp_path))

    assert first == second
    fetch.assert_awaited_once()
