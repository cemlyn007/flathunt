"""The last step of every pipeline: merge what was extracted, then filter again."""

import logging
from collections.abc import Iterable, Mapping, Sequence
from typing import Any, NamedTuple

from flathunt.commute.matching import MatchedProperty
from flathunt.extraction.models import ExtractedAttributes
from flathunt.listings.filters import (
    Criteria,
    apply_checks,
    check_below_ground,
    check_delisted,
    check_floorplans,
    check_size,
)
from flathunt.listings.model import Listing

__all__ = ["FinalMatches", "final_matches"]


class FinalMatches(NamedTuple):
    """The listings to notify about, and how many there were before filtering."""

    listings: list[Listing]
    merged_count: int


def final_matches(
    matched: Sequence[MatchedProperty],
    candidates: Iterable[Listing],
    extracted: Mapping[str, ExtractedAttributes],
    criteria: Criteria,
    log: logging.Logger,
) -> FinalMatches:
    """Complete the matched listings and drop those the new facts rule out.

    The candidate filters ran before the extraction, and for Rightmove's search
    before the advert page was fetched. Only now can a listing turn out to be
    delisted, below ground, too small or without a floor plan.

    Args:
        matched: Listings that passed the commute filter, with their durations.
        candidates: The listings themselves, matched or not.
        extracted: Attributes read by Claude, keyed by listing ID.
        criteria: The floor-plan, size and below-ground criteria.
        log: Logger for excluded listings and why.
    """
    by_id = {listing.id: listing for listing in candidates}
    merged: list[Listing] = []
    for match in matched:
        listing = by_id.get(match.property_id)
        if listing is None:
            log.warning(
                "Matched listing %s is not a candidate; skipping.", match.property_id
            )
            continue
        attributes = extracted.get(str(match.property_id), ExtractedAttributes())
        merged.append(_merge(listing, attributes, match.commute_durations))

    result = apply_checks(
        merged,
        {
            "delisted": check_delisted,
            "floor plans": lambda listing: check_floorplans(listing, criteria),
            "below ground": lambda listing: check_below_ground(listing, criteria),
            "size": lambda listing: check_size(listing, criteria.min_square_meters),
        },
        log,
    )
    log.info(
        "%d / %d listing(s) remain after the final filters (left after each: %s).",
        len(result.listings),
        len(merged),
        result.counts,
    )
    return FinalMatches(result.listings, len(merged))


def _merge(
    listing: Listing,
    attributes: ExtractedAttributes,
    commute_durations: list[int | None],
) -> Listing:
    """Add the extracted attributes, which never replace what the site states."""
    updates: dict[str, Any] = {
        "commute_durations": commute_durations,
        "is_below_ground": attributes.is_below_ground(),
    }
    if (floor_plan := attributes.floor_plan) is not None:
        updates |= {
            "extracted_sqm": floor_plan.total_sqm,
            "extracted_sqm_breakdown": floor_plan.breakdown_csv,
        }
    if (description := attributes.description) is not None:
        updates |= {
            "extracted_tenure_type": description.tenure_type,
            "extracted_years_remaining_on_lease": description.years_remaining_on_lease,
            "extracted_annual_service_charge": description.annual_service_charge,
            "extracted_annual_ground_rent": description.annual_ground_rent,
            "extracted_council_tax_band": description.council_tax_band,
        }
        if listing.bedrooms is None:
            updates["bedrooms"] = description.bedrooms
        if listing.bathrooms is None:
            updates["bathrooms"] = description.bathrooms
    return listing.model_copy(update=updates)
