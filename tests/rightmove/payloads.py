"""Raw Rightmove payloads shared by tests."""

from typing import Any


def living_costs(**overrides: Any) -> dict[str, Any]:
    """Return a detail page's ``livingCosts``, which always has every key."""
    return {
        "councilTaxExempt": False,
        "councilTaxIncluded": False,
        "annualGroundRent": None,
        "groundRentReviewPeriodInYears": None,
        "groundRentPercentageIncrease": None,
        "annualServiceCharge": None,
        "councilTaxBand": None,
        "domesticRates": None,
        **overrides,
    }
