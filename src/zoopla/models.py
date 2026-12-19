from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel

# Zoopla shows at most this many listings in one alert email, whatever number
# the subject announces.
MAX_LISTINGS_PER_ALERT_EMAIL = 10


class AlertType(StrEnum):
    PRICE_REDUCED = "price_reduced"
    NEW_LISTING = "new_listing"


class ZooplaProperty(BaseModel):
    listing_id: str
    url: str
    image_url: str | None
    price_gbp: int | None
    price_text: str
    reduction_gbp: int | None
    reduction_text: str | None
    property_type: str | None
    address: str | None
    agent_logo_url: str | None
    agent_phone: str | None


class ZooplaPropertyAlert(BaseModel):
    message_id: str
    subject: str
    received_at: datetime
    alert_type: AlertType
    properties: list[ZooplaProperty]
    # How many listings the email says it reports (from its subject or
    # headline); None when it does not say.
    declared_count: int | None = None
    # Distinct listing IDs linked anywhere in the email, counted without
    # relying on its layout. Includes "similar properties" suggestions.
    linked_listing_count: int = 0
    # Set when the email could not be read at all, so there is nothing to
    # count; the alert then stands in for the email with no properties.
    parse_error: str | None = None

    @property
    def missing_count(self) -> int:
        """Listings the email reports that the parser did not return.

        Non-zero means the parser no longer matches Zoopla's email layout.
        """
        if self.parse_error is not None:
            return 1
        if self.declared_count is not None:
            expected = min(self.declared_count, MAX_LISTINGS_PER_ALERT_EMAIL)
        else:
            expected = 1 if self.linked_listing_count else 0
        return max(0, expected - len(self.properties))


class ZooplaListingDetail(BaseModel):
    listing_id: str
    url: str
    price_gbp: int | None
    price_qualifier: str | None
    address: str | None
    property_type: str | None
    bedrooms: int | None
    bathrooms: int | None
    receptions: int | None
    floor_area_sqft: int | None
    tenure: str | None
    service_charge: str | None
    council_tax_band: str | None
    ground_rent: str | None
    ground_rent_review_date: str | None
    chain_free: bool | None
    listing_condition: str | None
    description: str | None
    key_features: list[str]
    agent_name: str | None
    agent_logo_url: str | None
    image_urls: list[str]
    floorplan_urls: list[str] = []
    date_posted: datetime | None
    latitude: float | None
    longitude: float | None


class ZooplaListingFetchResult(BaseModel):
    """Outcome of fetching a Zoopla listing's advert page.

    ``is_delisted`` is True only when Zoopla confirmed that the listing is gone.
    Any other page that could not be read (bot wall, timeout, parse error, ...)
    leaves both fields at their defaults: whether the listing still exists is
    then unknown.
    """

    detail: ZooplaListingDetail | None = None
    is_delisted: bool = False
