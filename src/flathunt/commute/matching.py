"""Match listings on commute time, whichever site they came from."""

import asyncio
import logging
from collections.abc import Sequence
from typing import NamedTuple

from flathunt.commute.coords import CommuteDest
from flathunt.filters import within_commute_limits
from flathunt.models import MatchedProperty
from flathunt.property_search import get_commute_durations
from flathunt.storage.cache import ModelCache


class CommuteCandidate(NamedTuple):
    """A listing to match on commute time. Its coordinates may be unknown."""

    property_id: int
    lon: float | None
    lat: float | None


def match_by_commute(
    candidates: Sequence[CommuteCandidate],
    dests: Sequence[CommuteDest],
    journey_cache: ModelCache[int | None],
    tfl_api_key: str,
    log: logging.Logger,
) -> list[MatchedProperty]:
    """Keep the listings whose commute to every destination is short enough.

    A listing is rejected only when a known duration exceeds its limit. One
    without coordinates is kept with empty durations, as is every listing when
    there are no destinations.

    Args:
        candidates: Listings to match.
        dests: Commute destinations with their time limits.
        journey_cache: Persistent cache for journey durations.
        tfl_api_key: TfL API application key.
        log: Logger for progress and rejected listings.

    Returns:
        The listings kept, each with its durations in minutes aligned with
        ``dests``. Listings without coordinates come first; otherwise the order
        of ``candidates`` is preserved.
    """
    if not candidates:
        log.info("No candidate listings to evaluate.")
        return []
    if not dests:
        log.warning("No commute destinations configured; keeping all listings.")
        return [
            MatchedProperty(property_id=c.property_id, commute_durations=[])
            for c in candidates
        ]

    matched: list[MatchedProperty] = []
    located_ids: list[int] = []
    origins: list[tuple[float, float]] = []
    for property_id, lon, lat in candidates:
        if lon is None or lat is None:
            log.info(
                "Listing %s has no coordinates; keeping as commute-unknown.",
                property_id,
            )
            matched.append(
                MatchedProperty(property_id=property_id, commute_durations=[])
            )
        else:
            located_ids.append(property_id)
            origins.append((lon, lat))

    log.info(
        "Fetching TfL commute durations for %d listing(s) x %d destination(s).",
        len(origins),
        len(dests),
    )
    all_durations = asyncio.run(
        get_commute_durations(origins, dests, journey_cache, tfl_api_key, log=log)
    )

    for property_id, durations in zip(located_ids, all_durations, strict=True):
        if within_commute_limits(durations, dests):
            matched.append(
                MatchedProperty(property_id=property_id, commute_durations=durations)
            )
        else:
            log.info(
                "Listing %s failed commute filter (durations=%s).",
                property_id,
                durations,
            )

    log.info("%d / %d listing(s) passed commute filter.", len(matched), len(candidates))
    return matched
