"""Which advert pages the Zoopla fetch asset returns and caches."""

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import dagster as dg
import pytest

from flathunt.cache import ModelCache
from flathunt.defs.resources import CacheResource, ZooplaResource
from flathunt.defs.zoopla import zoopla_enriched_properties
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
        patch("flathunt.defs.zoopla.enriched.ZooplaClient", return_value=client),
        patch("flathunt.defs.zoopla.enriched.asyncio.sleep", new=AsyncMock()),
    ):
        yield client.get_listing_detail


def _run(
    tmp_path: Path, *alerts: ZooplaPropertyAlert
) -> tuple[list[str], dict[str, Any]]:
    context = dg.build_asset_context()
    pages = zoopla_enriched_properties(
        context,
        cache=CacheResource(data_dir=str(tmp_path)),
        zoopla=ZooplaResource(),
        zoopla_property_alerts=list(alerts),
    )
    assert isinstance(pages, list)
    metadata = context.get_output_metadata("result")
    assert metadata is not None
    return [page.listing_id for page in pages], dict(metadata)


def test_only_pages_that_could_be_read_are_returned_and_cached(
    tmp_path: Path, get_listing_detail: AsyncMock
) -> None:
    # Given  one readable page, one that raises, and one that stays empty
    get_listing_detail.side_effect = [
        _page("1", address="1 Test Street"),
        ValueError("unexpected payload"),
        _page("3"),
        _page("3"),
    ]

    # When   the pages are fetched
    read, metadata = _run(tmp_path, _alert("1", "2"), _alert("2", "3"))

    # Then   only the first is returned, and the others are counted
    assert read == ["1"]
    assert metadata["total_count"] == 1
    assert metadata["unread_count"] == 2
    assert metadata["cache_hit_count"] == 0

    # And    only the first was cached, so the others are tried again
    cache = ModelCache(ZooplaListingDetail, tmp_path / "zoopla_detail_cache.db")
    assert cache.get("1").address == "1 Test Street"
    get_listing_detail.reset_mock()
    get_listing_detail.side_effect = [
        _page("2", address="2 Test Street"),
        _page("3", latitude=51.5, longitude=-0.1),
    ]
    read, metadata = _run(tmp_path, _alert("1", "2", "3"))
    assert read == ["1", "2", "3"]
    assert metadata["unread_count"] == 0
    assert metadata["cache_hit_count"] == 1
    assert [call.args[0] for call in get_listing_detail.call_args_list] == [
        _url("2"),
        _url("3"),
    ]


def test_an_empty_page_is_tried_twice(
    tmp_path: Path, get_listing_detail: AsyncMock
) -> None:
    get_listing_detail.side_effect = [_page("1"), _page("1", address="1 Test Street")]

    assert _run(tmp_path, _alert("1"))[0] == ["1"]
