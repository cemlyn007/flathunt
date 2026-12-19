"""How completely a batch of listings could be read, whichever site they are on."""

from collections.abc import Iterable

from flathunt.listings.model import Listing
from flathunt.storage.parse_guard import FillReport, evaluate_fill

__all__ = ["listing_fill_report"]


def listing_fill_report(listings: Iterable[Listing]) -> FillReport:
    """Measure how completely the listings' advert pages were fetched and parsed.

    Listings the site confirmed as delisted are left out: there is no page to
    parse. A listing counts as failed when its page could not be read. The core
    fields are then measured over the pages that were.

    Args:
        listings: The listings of the alert emails, before any filter.
    """
    live = [listing for listing in listings if not listing.is_delisted]
    read = [listing for listing in live if listing.page_read]
    return evaluate_fill(
        attempted=len(live),
        failed=len(live) - len(read),
        missing={
            "address": sum(not x.display_address for x in read),
            "price": sum(x.price_gbp is None for x in read),
            "coordinates": sum(x.latitude is None or x.longitude is None for x in read),
            "bedrooms": sum(x.bedrooms is None for x in read),
            "description": sum(not x.description for x in read),
            # A page that shows no floor plan rejects the listing, so a parser
            # that stops finding them would otherwise go unnoticed.
            "floorplans": sum(not x.floorplan_count for x in read),
        },
        # Studios and plots are listed without a bedroom count.
        max_missing_share={"bedrooms": 0.5},
    )
