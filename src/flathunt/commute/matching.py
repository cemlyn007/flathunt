"""Match listings on commute time, whichever site they came from."""

import asyncio
import logging
from collections.abc import Sequence

import pydantic

from flathunt.commute.coords import CommuteDest
from flathunt.commute.journeys import get_commute_durations
from flathunt.listings.model import Listing
from flathunt.storage.cache import ModelCache


class MatchedProperty(pydantic.BaseModel):
    """A property that passed the commute filter, with its per-destination durations."""

    property_id: int
    commute_durations: list[int | None]


def within_commute_limits(
    durations: Sequence[int | None], queries: Sequence[CommuteDest]
) -> bool:
    """Check whether no known commute duration exceeds its query's maximum.

    Args:
        durations: Commute durations (minutes) aligned with ``queries``.
            ``None`` indicates an unknown duration, which never fails the check.
        queries: Commute destinations with their time limits.

    Returns:
        ``False`` if any known duration is over its limit, otherwise ``True``.
    """
    return not any(
        d is not None and d > query.max_duration
        for d, query in zip(durations, queries, strict=True)
    )


def match_by_commute(
    candidates: Sequence[Listing],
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
            MatchedProperty(property_id=listing.id, commute_durations=[])
            for listing in candidates
        ]

    matched: list[MatchedProperty] = []
    located_ids: list[int] = []
    origins: list[tuple[float, float]] = []
    for listing in candidates:
        if listing.longitude is None or listing.latitude is None:
            log.info(
                "Listing %s has no coordinates; keeping as commute-unknown.",
                listing.id,
            )
            matched.append(
                MatchedProperty(property_id=listing.id, commute_durations=[])
            )
        else:
            located_ids.append(listing.id)
            origins.append((listing.longitude, listing.latitude))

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
