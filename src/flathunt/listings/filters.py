"""The rules that exclude a listing, shared by every pipeline.

Each ``check_*`` function returns why a listing must be excluded, or ``None`` to
keep it. An unknown value always keeps it.
"""

import logging
from collections.abc import Callable, Iterable, Mapping
from typing import NamedTuple, Protocol

from flathunt.listings.model import Listing

__all__ = [
    "Criteria",
    "FilterResult",
    "apply_checks",
    "check_below_ground",
    "check_delisted",
    "check_size",
]

type Check = Callable[[Listing], str | None]


class Criteria(Protocol):
    """The search criteria the rules need; ``SearchCriteriaResource`` has them."""

    @property
    def min_square_meters(self) -> float: ...
    @property
    def exclude_below_ground(self) -> bool: ...


class FilterResult(NamedTuple):
    """The listings kept, and how many were left after each check."""

    listings: list[Listing]
    counts: dict[str, int]


def apply_checks(
    listings: Iterable[Listing], checks: Mapping[str, Check], log: logging.Logger
) -> FilterResult:
    """Apply each check in turn to the listings that passed the ones before it.

    Args:
        listings: Listings to filter; their order is preserved.
        checks: Checks in the order to apply them, keyed by the name under which
            to count the listings left.
        log: Logger for excluded listings and why.
    """
    kept = list(listings)
    counts: dict[str, int] = {}
    for name, check in checks.items():
        passed = []
        for listing in kept:
            reason = check(listing)
            if reason is None:
                passed.append(listing)
            else:
                log.info("Listing %s %s; excluding.", listing.id, reason)
        kept = passed
        counts[name] = len(kept)
    return FilterResult(kept, counts)


def check_delisted(listing: Listing) -> str | None:
    """Exclude a listing its site confirmed as gone, not one that failed to load."""
    return "is confirmed delisted" if listing.is_delisted else None


def check_below_ground(listing: Listing, criteria: Criteria) -> str | None:
    if criteria.exclude_below_ground and listing.is_below_ground:
        return "is below ground"
    return None


def check_size(listing: Listing, min_square_meters: float) -> str | None:
    sqm = listing.size_sqm
    if sqm is None or sqm >= min_square_meters:
        return None
    return f"has {sqm:.1f} sqm, below the minimum of {min_square_meters:.1f}"
