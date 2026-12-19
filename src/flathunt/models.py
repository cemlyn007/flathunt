import pydantic

SQFT_TO_SQM = 0.09290304

# ============================================================================
# Utility Functions
# ============================================================================


def parse_display_size_sqm(display_size: str | None) -> float | None:
    """Parse a Rightmove display_size field to square meters.

    Handles both square feet and square metres display formats as used by
    Rightmove properties. Properties with no size information return None.

    Args:
        display_size: The display_size field from a Rightmove property, e.g.
            "1,234 sq. ft." or "115 sqm". May be None.

    Returns:
        The property size in square metres, or None if not available.
    """
    if not display_size:
        return None

    if display_size.endswith(" sq. ft."):
        try:
            square_ft = int(display_size.removesuffix(" sq. ft.").replace(",", ""))
            return float(int(square_ft * SQFT_TO_SQM))
        except (ValueError, AttributeError):
            return None
    elif display_size.endswith(" sqm"):
        try:
            return float(int(display_size.removesuffix(" sqm").replace(",", "")))
        except (ValueError, AttributeError):
            return None

    return None


# ============================================================================
# Intermediate Models
# ============================================================================


class MatchedProperty(pydantic.BaseModel):
    """A property that passed the commute filter, with its per-destination durations."""

    property_id: int
    commute_durations: list[int | None]
