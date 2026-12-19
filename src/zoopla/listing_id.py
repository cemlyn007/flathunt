"""Listing IDs in Zoopla URLs, shared by the alert-email and listing-page parsers."""

import re

__all__ = ["LISTING_ID", "extract_listing_id"]

LISTING_ID = re.compile(r"/details/(\d+)/")


def extract_listing_id(url: str) -> str | None:
    match = LISTING_ID.search(url)
    return match.group(1) if match else None
