from rightmove.models.base import CamelCaseModel


class LivingCosts(CamelCaseModel):
    council_tax_exempt: bool
    council_tax_included: bool
    annual_ground_rent: float | None
    ground_rent_review_period_in_years: int | None
    ground_rent_percentage_increase: float | None
    annual_service_charge: float | None
    council_tax_band: str | None
    domestic_rates: float | None = None
