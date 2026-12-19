"""Journey durations from TfL, fetched through the journey cache."""

import asyncio
import datetime
import json
import logging
from collections.abc import AsyncIterator, Sequence
from itertools import starmap

import tfl.api
import tfl.exceptions
import tfl.models
from flathunt.commute.coords import CommuteDest
from flathunt.storage.cache import ModelCache

logger = logging.getLogger(__name__)

COMMUTE_ARRIVAL_TIME = datetime.time(9, 0, 0, tzinfo=datetime.UTC)


async def fetch_journey_results(
    client: tfl.api.Tfl, lon: float, lat: float, query_lon: float, query_lat: float
) -> int | None:
    """Fetch the minimum TfL journey duration from a property to a destination.

    Args:
        client: An authenticated TfL API client.
        lon: Longitude of the origin (property location) in WGS84.
        lat: Latitude of the origin (property location) in WGS84.
        query_lon: Longitude of the destination in WGS84.
        query_lat: Latitude of the destination in WGS84.

    Returns:
        The minimum journey duration in minutes, or ``None`` if the journey
        could not be determined (disambiguation result or API error).
    """
    try:
        arrival_datetime = tfl.api.get_next_datetime(COMMUTE_ARRIVAL_TIME)
        try:
            journey_results = await client.get_journey_results(
                from_location=(lat, lon),
                to_location=(query_lat, query_lon),
                arrival_datetime=arrival_datetime,
                modes=[
                    tfl.models.ModeId.TUBE,
                    tfl.models.ModeId.OVERGROUND,
                    tfl.models.ModeId.DLR,
                    tfl.models.ModeId.ELIZABETH_LINE,
                    tfl.models.ModeId.WALKING,
                ],
                use_multi_modal_call=False,
            )
        except tfl.exceptions.JourneyNotFoundError:
            logger.info(
                "No journey found at %s from (%s, %s) to (%s, %s).",
                arrival_datetime.isoformat(),
                lon,
                lat,
                query_lon,
                query_lat,
            )
            return None

        if isinstance(journey_results, tfl.models.DisambiguationResult):
            logger.error(
                "Disambiguation result for journey from (%s, %s) to (%s, %s)",
                lon,
                lat,
                query_lon,
                query_lat,
            )
            return None
        return min(journey.duration for journey in journey_results.journeys)
    except Exception:
        logger.exception(
            "Exception fetching journey from (%s, %s) to (%s, %s)",
            lon,
            lat,
            query_lon,
            query_lat,
        )
        return None


async def get_properties_journey_duration_cached(
    to_froms: Sequence[tuple[float, float, float, float]],
    cache: ModelCache[int | None],
    tfl_api_key: str,
) -> AsyncIterator[tuple[int, int | None]]:
    """Async generator yielding ``(index, duration)`` pairs as results are resolved.

    Cache hits are yielded first in index order; misses are fetched concurrently
    and yielded as they complete.

    Args:
        to_froms: A list of ``(from_lon, from_lat, to_lon, to_lat)`` tuples.
        cache: Persistent cache mapping journey keys to durations in minutes.
        tfl_api_key: TfL API application key.

    Yields:
        ``(index, duration)`` pairs aligned with ``to_froms``. Duration is
        ``None`` if the journey is unavailable.
    """
    to_fetch: list[tuple[int, float, float, float, float]] = []
    for i, (lon, lat, query_lon, query_lat) in enumerate(to_froms):
        key = json.dumps({"from": (lon, lat), "to": (query_lon, query_lat)})
        try:
            yield i, cache.get(key)
        except KeyError:
            to_fetch.append((i, lon, lat, query_lon, query_lat))

    if to_fetch:
        client = tfl.api.Tfl(app_key=tfl_api_key)

        async def _fetch_one(
            i: int, lon: float, lat: float, query_lon: float, query_lat: float
        ) -> tuple[int, int | None]:
            duration = await fetch_journey_results(
                client, lon, lat, query_lon, query_lat
            )
            key = json.dumps({"from": (lon, lat), "to": (query_lon, query_lat)})
            if duration is not None:
                cache.update([(key, duration)])
            return i, duration

        for coro in asyncio.as_completed(list(starmap(_fetch_one, to_fetch))):
            yield await coro


async def get_commute_durations(
    origins: Sequence[tuple[float, float]],
    queries: Sequence[CommuteDest],
    cache: ModelCache[int | None],
    tfl_api_key: str,
    *,
    log: logging.Logger = logger,
) -> list[list[int | None]]:
    """Compute TfL commute durations from each origin to each query destination.

    Args:
        origins: ``(lon, lat)`` pairs whose commute times are required.
        queries: List of ``CommuteDest`` values defining commute destinations.
        cache: Persistent cache for journey durations.
        tfl_api_key: TfL API application key.
        log: Logger for progress messages.

    Returns:
        A list aligned with ``origins``. Each element is a list of durations
        (minutes) aligned with ``queries``. ``None`` indicates an unavailable
        journey.
    """
    flat_to_froms: list[tuple[float, float, float, float]] = [
        (lon, lat, query.lon, query.lat) for lon, lat in origins for query in queries
    ]
    total = len(flat_to_froms)
    results: list[int | None] = [None] * total
    received = 0
    async for idx, duration in get_properties_journey_duration_cached(
        flat_to_froms, cache, tfl_api_key
    ):
        results[idx] = duration
        received += 1
        if received % 10 == 0 or received == total:
            log.info("Journey results: %d / %d.", received, total)
    n = len(queries)
    return [results[i * n : (i + 1) * n] for i in range(len(origins))]
