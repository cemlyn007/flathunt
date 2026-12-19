"""Which advert pages the Zoopla fetch asset returns and caches."""

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import dagster as dg
import pytest

from flathunt.defs.resources import CacheResource, ZooplaResource
from flathunt.defs.zoopla import zoopla_enriched_properties
from flathunt.storage.cache import ModelCache
from zoopla.client import ListingRemovedError
from zoopla.models import (
    AlertType,
    ZooplaListingDetail,
    ZooplaProperty,
    ZooplaPropertyAlert,
)


def _url(listing_id: str) -> str:
    return f"https://www.zoopla.co.uk/for-sale/details/{listing_id}/"


def _page(listing_id: str, **known: Any) -> ZooplaListingDetail:
    """Return a page; without an address or coordinates it counts as not read."""
    fields: dict[str, Any] = dict.fromkeys(ZooplaListingDetail.model_fields) | {
        "listing_id": listing_id,
        "url": _url(listing_id),
        "key_features": [],
        "image_urls": [],
        "floorplan_urls": [],
    }
    return ZooplaListingDetail(**(fields | known))


def _alert(*listing_ids: str) -> ZooplaPropertyAlert:
    unknown: dict[str, Any] = dict.fromkeys(ZooplaProperty.model_fields)
    cards = [
        ZooplaProperty(
            **(unknown | {"listing_id": i, "url": _url(i), "price_text": ""})
        )
        for i in listing_ids
    ]
    return ZooplaPropertyAlert(
        message_id="<alert@example.com>",
        subject="New listings",
        received_at=datetime(2026, 1, 1, tzinfo=UTC),
        alert_type=AlertType.NEW_LISTING,
        properties=cards,
    )


@pytest.fixture
def get_listing_detail() -> Iterator[AsyncMock]:
    """Stand in for the browser, and skip the pauses between pages."""
    client = MagicMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=None)
    client.get_listing_detail = AsyncMock()
    with (
        patch("flathunt.sources.zoopla.details.ZooplaClient", return_value=client),
        patch("flathunt.sources.zoopla.details.asyncio.sleep", new=AsyncMock()),
    ):
        yield client.get_listing_detail


def _run(
    tmp_path: Path, *alerts: ZooplaPropertyAlert
) -> tuple[dict[str, str], dict[str, Any]]:
    """Return what became of each listing's page, and the asset's metadata."""
    context = dg.build_asset_context()
    pages = zoopla_enriched_properties(
        context,
        cache=CacheResource(data_dir=str(tmp_path)),
        zoopla=ZooplaResource(),
        zoopla_property_alerts=list(alerts),
    )
    assert isinstance(pages, dict)
    metadata = context.get_output_metadata("result")
    assert metadata is not None
    outcomes = {
        listing_id: "read"
        if fetched.detail is not None
        else "delisted"
        if fetched.is_delisted
        else "unread"
        for listing_id, fetched in pages.items()
    }
    return outcomes, dict(metadata)


def test_only_pages_that_could_be_read_are_cached(
    tmp_path: Path, get_listing_detail: AsyncMock
) -> None:
    # Given  a readable page, one that raises, one that stays empty, and a removed
    #        advert
    get_listing_detail.side_effect = [
        _page("1", address="1 Test Street"),
        ValueError("unexpected payload"),
        _page("3"),
        _page("3"),
        ListingRemovedError("status 404"),
    ]

    # When   the pages are fetched
    outcomes, metadata = _run(tmp_path, _alert("1", "2"), _alert("2", "3", "4"))

    # Then   only a confirmed removal counts as delisted
    assert outcomes == {"1": "read", "2": "unread", "3": "unread", "4": "delisted"}
    assert metadata["total_count"] == 1
    assert metadata["unread_count"] == 2
    assert metadata["delisted_count"] == 1
    assert metadata["cache_hit_count"] == 0

    # And    only the first was cached, so the others are tried again
    cache = ModelCache(ZooplaListingDetail, tmp_path / "zoopla_detail_cache.db")
    assert cache.get("1").address == "1 Test Street"
    get_listing_detail.reset_mock()
    get_listing_detail.side_effect = [
        _page("2", address="2 Test Street"),
        _page("3", latitude=51.5, longitude=-0.1),
        _page("4", address="4 Test Street"),
    ]
    outcomes, metadata = _run(tmp_path, _alert("1", "2", "3", "4"))
    assert outcomes == dict.fromkeys(["1", "2", "3", "4"], "read")
    assert metadata["unread_count"] == 0
    assert metadata["cache_hit_count"] == 1
    assert [call.args[0] for call in get_listing_detail.call_args_list] == [
        _url("2"),
        _url("3"),
        _url("4"),
    ]


def test_an_empty_page_is_tried_twice(
    tmp_path: Path, get_listing_detail: AsyncMock
) -> None:
    get_listing_detail.side_effect = [_page("1"), _page("1", address="1 Test Street")]

    assert _run(tmp_path, _alert("1"))[0] == {"1": "read"}
