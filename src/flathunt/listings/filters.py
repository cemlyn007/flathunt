"""The rules that exclude a listing, shared by every pipeline.

Each ``check_*`` function returns why a listing must be excluded, or ``None`` to
keep it. An unknown value always keeps it.
"""

import logging
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import NamedTuple, Protocol

from shapely.geometry import Point
from shapely.geometry.polygon import Polygon

from flathunt.commute.geometry import wgs84_to_bng
from flathunt.listings.model import Listing

__all__ = [
    "Criteria",
    "FilterResult",
    "apply_checks",
    "check_below_ground",
    "check_delisted",
    "check_size",
    "filter_candidates",
    "has_required_features",
]

# A listing with fewer photos tells too little to be worth a look.
MIN_PHOTOS = 3

type Check = Callable[[Listing], str | None]


class Criteria(Protocol):
    """The search criteria the rules need; ``SearchCriteriaResource`` has them."""

    @property
    def min_budget(self) -> float: ...
    @property
    def max_budget(self) -> float: ...
    @property
    def has_floorplans(self) -> bool: ...
    @property
    def has_images(self) -> bool: ...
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


def check_price(listing: Listing, criteria: Criteria) -> str | None:
    price = listing.price_gbp
    if price is None or criteria.min_budget <= price <= criteria.max_budget:
        return None
    return (
        f"costs £{price:,}, outside the budget of "
        f"£{criteria.min_budget:,.0f} to £{criteria.max_budget:,.0f}"
    )


def check_floorplans(listing: Listing, criteria: Criteria) -> str | None:
    if criteria.has_floorplans and listing.floorplan_count == 0:
        return "has no floor plan"
    return None


def check_photos(listing: Listing, criteria: Criteria) -> str | None:
    count = listing.photo_count
    if criteria.has_images and count is not None and count < MIN_PHOTOS:
        return f"has only {count} photo(s)"
    return None


def check_reachable(listing: Listing, reachable_area: Sequence[Polygon]) -> str | None:
    """Exclude a listing outside the area, given in British National Grid metres."""
    if listing.latitude is None or listing.longitude is None:
        return None
    point = Point(wgs84_to_bng(listing.longitude, listing.latitude))
    if any(polygon.contains(point) for polygon in reachable_area):
        return None
    return (
        f"at ({listing.latitude:.4f}, {listing.longitude:.4f}) is outside the "
        "reachable area"
    )


def check_below_ground(listing: Listing, criteria: Criteria) -> str | None:
    if criteria.exclude_below_ground and listing.is_below_ground:
        return "is below ground"
    return None


def check_size(listing: Listing, min_square_meters: float) -> str | None:
    sqm = listing.size_sqm
    if sqm is None or sqm >= min_square_meters:
        return None
    return f"has {sqm:.1f} sqm, below the minimum of {min_square_meters:.1f}"


def filter_candidates(
    listings: Sequence[Listing],
    criteria: Criteria,
    reachable_area: Sequence[Polygon],
    log: logging.Logger,
) -> FilterResult:
    """Apply every filter that needs no commute time and no extraction.

    Args:
        listings: Listings to filter; their order is preserved.
        criteria: Budget, feature and size criteria.
        reachable_area: Polygons in British National Grid metres. When empty,
            every listing with known coordinates is excluded.
        log: Logger for excluded listings and why.

    Returns:
        The listings kept, and the counts the candidate assets publish.
    """
    result = apply_checks(
        listings,
        {
            "after_delisted": check_delisted,
            "after_price": lambda listing: check_price(listing, criteria),
            "after_floorplans": lambda listing: check_floorplans(listing, criteria),
            "after_photos": lambda listing: check_photos(listing, criteria),
            "after_isochrone": lambda listing: check_reachable(listing, reachable_area),
            "after_size": lambda listing: check_size(
                listing, criteria.min_square_meters
            ),
        },
        log,
    )
    for listing in result.listings:
        known = {
            "price": listing.price_gbp,
            "photo count": listing.photo_count,
            "latitude": listing.latitude,
            "longitude": listing.longitude,
        }
        if unknown := [name for name, value in known.items() if value is None]:
            log.info("Listing %s kept with unknown %s.", listing.id, ", ".join(unknown))
    counts = {
        "total_count": len(listings),
        **result.counts,
        "candidate_count": len(result.listings),
    }
    log.info("Candidate filters: %s", counts)
    return FilterResult(result.listings, counts)


def has_required_features(listing: Listing, criteria: Criteria) -> bool:
    """Return whether a listing passes the photo, floor-plan and size filters.

    For Rightmove's search, which applies the budget and the area on its own: the
    server filters on price, and knows the period a rent is stated for.
    """
    return (
        check_photos(listing, criteria) is None
        and check_floorplans(listing, criteria) is None
        and check_size(listing, criteria.min_square_meters) is None
    )
