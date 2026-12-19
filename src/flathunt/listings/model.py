"""The listing model shared by every pipeline, whichever site a listing is on."""

from typing import Literal

import pydantic

from flathunt.listings.size import parse_display_size_sqm

__all__ = ["SITE_NAMES", "Listing", "Source"]

type Source = Literal["rightmove", "zoopla"]

# How each site is named to the reader of an email.
SITE_NAMES: dict[Source, str] = {"rightmove": "Rightmove", "zoopla": "Zoopla"}


class Listing(pydantic.BaseModel):
    """A property for sale or rent, as far as it is known so far.

    Each site's ``convert`` module in ``flathunt.sources`` builds one from the
    site's own data. Later stages add to it: first what Rightmove's detail page
    states, then commute durations and the ``extracted_*`` values read by Claude.

    ``None`` always means unknown, and an unknown value never excludes a listing.
    """

    # The ID is only unique within its source. Together they are the key under
    # which a listing is recorded as already emailed.
    id: int
    source: Source
    display_address: str
    # The full address of the advert page.
    property_url: str | None = None

    # The figure the site shows: an asking price, or a rent for whatever period
    # the site states it for.
    price_gbp: int | None = None
    bedrooms: int | None = None
    bathrooms: int | None = None
    photo_count: int | None = None
    floorplan_count: int | None = None

    description: str | None = None

    latitude: float | None = None
    longitude: float | None = None

    # Floor area: as text from a search result or card, as a number from the
    # detail page, and read from the floor plan. ``size_sqm`` chooses.
    display_size: str | None = None
    detail_sqm: float | None = None
    extracted_sqm: float | None = None
    extracted_sqm_breakdown: str | None = None

    council_tax_band: str | None = None
    extracted_council_tax_band: str | None = None
    annual_ground_rent: float | None = None
    extracted_annual_ground_rent: float | None = None
    ground_rent_review_period_in_years: int | None = None
    ground_rent_percentage_increase: float | None = None
    annual_service_charge: float | None = None
    extracted_annual_service_charge: float | None = None
    tenure_type: str | None = None
    extracted_tenure_type: str | None = None
    years_remaining_on_lease: int | None = None
    extracted_years_remaining_on_lease: int | None = None

    # Minutes to each commute destination, in the configured order.
    commute_durations: list[int | None] = []

    # Reconciled from the floor plan and the description.
    is_below_ground: bool | None = None

    # Whether the advert page was read. If not, only the email card or search
    # result is known.
    page_read: bool = False
    # The site confirmed that the listing is gone. A page that merely could not be
    # read leaves this False.
    is_delisted: bool = False

    @property
    def size_sqm(self) -> float | None:
        """Best known floor area in square metres, or None if genuinely unknown.

        Prefers a parseable ``display_size``, then the listing detail page's
        size, then the size extracted from the floor plan. A ``display_size``
        that cannot be parsed counts as missing.
        """
        for sqm in (parse_display_size_sqm(self.display_size), self.detail_sqm):
            if sqm is not None:
                return sqm
        return self.extracted_sqm
