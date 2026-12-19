"""What is asked of Claude about a listing, and what it answers."""

from typing import Literal

import pydantic

from flathunt.listings.size import SQFT_TO_SQM


class FloorPlanExtraction(pydantic.BaseModel):
    total: float | None = None
    breakdown: list[float] | None = None
    units: Literal["sq m", "sq ft"] | None = None
    below_ground: bool | None = None

    def is_empty(self) -> bool:
        return self.total is None and self.breakdown is None and self.units is None

    def get_total_sqm(self) -> float | None:
        if self.units is None:
            return None
        if self.total is not None:
            return self.total if self.units == "sq m" else self.total * SQFT_TO_SQM
        if self.breakdown:
            max_val = max(self.breakdown)
            return max_val if self.units == "sq m" else max_val * SQFT_TO_SQM
        return None

    def get_breakdown_csv(self) -> str | None:
        if not self.breakdown:
            return None
        if self.units == "sq m":
            return ",".join(f"{v:.1f}" for v in self.breakdown)
        return ",".join(f"{v * SQFT_TO_SQM:.1f}" for v in self.breakdown)


class FloorPlanResult(pydantic.BaseModel):
    total_sqm: float | None = None
    breakdown_csv: str | None = None
    below_ground: bool | None = None


class ExtractedPropertyInfo(pydantic.BaseModel):
    tenure_type: str | None = None
    years_remaining_on_lease: int | None = None
    annual_service_charge: float | None = None
    annual_ground_rent: float | None = None
    council_tax_band: str | None = None
    bedrooms: int | None = None
    bathrooms: int | None = None
    below_ground: bool | None = None


class ExtractedAttributes(pydantic.BaseModel):
    floor_plan: FloorPlanResult | None = None
    description: ExtractedPropertyInfo | None = None

    def is_below_ground(self) -> bool | None:
        """Reconcile the floor-plan and description below-ground signals.

        Conservative agreement: ``True`` only when at least one source says
        below-ground and neither contradicts it; ``False`` only when at least
        one says above-ground and neither says below-ground; ``None`` when both
        are unknown or the two sources directly conflict.
        """
        signals = [
            self.floor_plan.below_ground if self.floor_plan else None,
            self.description.below_ground if self.description else None,
        ]
        has_true = any(s is True for s in signals)
        has_false = any(s is False for s in signals)
        if has_true and not has_false:
            return True
        if has_false and not has_true:
            return False
        return None


class ListingExtractionInput(pydantic.BaseModel):
    listing_id: str
    description: str | None
    floor_plan_image_urls: list[str]
    needs_floor_plan: bool
    needs_description: bool
