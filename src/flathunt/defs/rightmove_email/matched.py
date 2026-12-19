import logging
from collections.abc import Iterator

import dagster as dg

from flathunt.anthropic_extraction import ExtractedAttributes
from flathunt.defs.resources import SearchCriteriaResource
from flathunt.models import FinalProperty, MatchedProperty

logger = logging.getLogger(__name__)

__all__ = ["rightmove_email_matched_properties"]


def _merge(
    prop: FinalProperty,
    attrs: ExtractedAttributes,
    commute_durations: list[int | None],
) -> FinalProperty:
    """Merge extracted attributes and commute durations into a candidate FinalProperty."""
    desc = attrs.description
    fp = attrs.floor_plan
    updates: dict = {
        "commute_durations": list(commute_durations),
        "extracted_sqm": fp.total_sqm if fp else None,
        "extracted_sqm_breakdown": fp.breakdown_csv if fp else None,
        "extracted_tenure_type": desc.tenure_type if desc else None,
        "extracted_years_remaining_on_lease": desc.years_remaining_on_lease
        if desc
        else None,
        "extracted_annual_service_charge": desc.annual_service_charge if desc else None,
        "extracted_annual_ground_rent": desc.annual_ground_rent if desc else None,
        "extracted_council_tax_band": desc.council_tax_band if desc else None,
        "is_below_ground": attrs.is_below_ground(),
    }
    if prop.bedrooms is None and desc and desc.bedrooms is not None:
        updates["bedrooms"] = desc.bedrooms
    if prop.bathrooms is None and desc and desc.bathrooms is not None:
        updates["bathrooms"] = desc.bathrooms
    return prop.model_copy(update=updates)


@dg.asset(group_name="rightmove_email", output_required=False)
def rightmove_email_matched_properties(
    context: dg.AssetExecutionContext,
    search_criteria: SearchCriteriaResource,
    rightmove_email_matched_ids: list[MatchedProperty],
    rightmove_email_candidate_properties: list[FinalProperty],
    rightmove_email_extracted_attributes: dict[str, ExtractedAttributes],
) -> Iterator[dg.Output[list[FinalProperty]] | dg.AssetObservation]:
    """Merge ExtractedAttributes into candidate FinalProperty objects and apply size filter.

    All cheap filters (price, photos, isochrone) and the commute filter have
    already been applied upstream.  This asset merges vision/LLM-extracted
    attributes into the surviving candidates, then applies a null-safe size filter.

    Args:
        context: Dagster execution context.
        search_criteria: Minimum floor area threshold.
        rightmove_email_matched_ids: Listings that passed all upstream filters,
            paired with per-destination commute durations.
        rightmove_email_candidate_properties: Enriched FinalProperty objects for
            candidates (with extracted_sqm=None; display_size may be set).
        rightmove_email_extracted_attributes: Vision/LLM-extracted attributes
            keyed by listing_id (string).

    Returns:
        Final properties ready for notification.
    """
    prop_by_id = {p.id: p for p in rightmove_email_candidate_properties}

    merged: list[FinalProperty] = []
    for matched in rightmove_email_matched_ids:
        prop = prop_by_id.get(matched.property_id)
        if prop is None:
            context.log.warning(
                "Matched property_id %s not found in candidates; skipping.",
                matched.property_id,
            )
            continue
        attrs = rightmove_email_extracted_attributes.get(
            str(matched.property_id), ExtractedAttributes()
        )
        merged.append(_merge(prop, attrs, matched.commute_durations))

    # Null-safe size filter: unknown size → KEPT.
    size_passed: list[FinalProperty] = []
    for fp in merged:
        if search_criteria.exclude_below_ground and fp.is_below_ground is True:
            context.log.info("Property %s is below ground; excluding.", fp.id)
            continue
        sqm = fp.size_sqm
        if sqm is None or sqm >= search_criteria.min_square_meters:
            size_passed.append(fp)
        else:
            context.log.info(
                "Property %s floor area %.1f sqm below minimum %.1f; excluding.",
                fp.id,
                sqm,
                search_criteria.min_square_meters,
            )

    metadata = {
        "matched_count": len(rightmove_email_matched_ids),
        "final_count": len(size_passed),
    }
    if not size_passed:
        yield dg.AssetObservation(asset_key=context.asset_key, metadata=metadata)
        return
    yield dg.Output(size_passed, metadata=metadata)
