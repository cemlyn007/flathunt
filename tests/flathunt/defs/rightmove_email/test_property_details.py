import asyncio
import time
from collections.abc import Coroutine
from datetime import datetime
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock, patch

import dagster as dg
import httpx
import pytest

import rightmove.models
from flathunt.defs.rightmove_email.property_details import (
    rightmove_email_property_details,
)
from rightmove.email_models import RightmoveProperty, RightmovePropertyAlert
from tests.rightmove.payloads import living_costs


def _make_details(
    listing_id: str, **overrides: Any
) -> rightmove.models.PropertyDetails:
    base: dict[str, Any] = {
        "id": listing_id,
        "livingCosts": living_costs(),
    }
    base.update(overrides)
    return rightmove.models.PropertyDetails.model_validate(base)


def _make_prop(listing_id: str) -> RightmoveProperty:
    return RightmoveProperty(
        listing_id=listing_id,
        url=f"/properties/{listing_id}",
        image_url=None,
        price_gbp=500000,
        price_text="£500,000",
        price_qualifier=None,
        is_reduced=False,
        property_type=None,
        address="1 Test St",
        marketed_by=None,
        agent_phone=None,
        photo_count=None,
        floorplan_count=None,
    )


def _make_alerts() -> list[RightmovePropertyAlert]:
    return [
        RightmovePropertyAlert(
            message_id="msg-1",
            subject="New Rightmove properties",
            received_at=datetime(2026, 5, 24, 9, 0, 0),
            properties=[_make_prop("1"), _make_prop("2")],
        )
    ]


def test_rightmove_email_property_details_fetches_each_unique_listing(
    tmp_path,
) -> None:
    alerts = _make_alerts()

    cache = MagicMock()
    cache.data_dir = str(tmp_path)

    details_by_id = {"1": _make_details("1"), "2": _make_details("2")}

    def _fake_get(path: str) -> rightmove.models.PropertyDetails:
        listing_id = path.split("/")[-1]
        return details_by_id[listing_id]

    mock_client = MagicMock()
    mock_client.get_property_details = AsyncMock(side_effect=_fake_get)

    with patch(
        "flathunt.defs.rightmove_email.property_details.rightmove.api.Rightmove",
        return_value=mock_client,
    ):
        result = asyncio.run(
            cast(
                Coroutine[
                    Any, Any, dict[str, rightmove.models.PropertyDetailsFetchResult]
                ],
                rightmove_email_property_details(
                    context=dg.build_asset_context(),
                    cache=cache,
                    rightmove_property_alerts=alerts,
                ),
            )
        )

    assert set(result.keys()) == {"1", "2"}
    assert mock_client.get_property_details.await_count == 2
    mock_client.get_property_details.assert_any_await("/properties/1")
    mock_client.get_property_details.assert_any_await("/properties/2")


def test_rightmove_email_property_details_dedupes_across_alerts(
    tmp_path,
) -> None:
    """Listing '1' appears in two alerts; it should only be fetched once."""
    alerts = [
        RightmovePropertyAlert(
            message_id="msg-1",
            subject="Alert 1",
            received_at=datetime(2026, 5, 24, 9, 0, 0),
            properties=[_make_prop("1")],
        ),
        RightmovePropertyAlert(
            message_id="msg-2",
            subject="Alert 2",
            received_at=datetime(2026, 5, 24, 10, 0, 0),
            properties=[_make_prop("1"), _make_prop("2")],
        ),
    ]

    cache = MagicMock()
    cache.data_dir = str(tmp_path)

    details_by_id = {"1": _make_details("1"), "2": _make_details("2")}

    def _fake_get(path: str) -> rightmove.models.PropertyDetails:
        listing_id = path.split("/")[-1]
        return details_by_id[listing_id]

    mock_client = MagicMock()
    mock_client.get_property_details = AsyncMock(side_effect=_fake_get)

    with patch(
        "flathunt.defs.rightmove_email.property_details.rightmove.api.Rightmove",
        return_value=mock_client,
    ):
        result = asyncio.run(
            cast(
                Coroutine[
                    Any, Any, dict[str, rightmove.models.PropertyDetailsFetchResult]
                ],
                rightmove_email_property_details(
                    context=dg.build_asset_context(),
                    cache=cache,
                    rightmove_property_alerts=alerts,
                ),
            )
        )

    assert set(result.keys()) == {"1", "2"}
    assert mock_client.get_property_details.await_count == 2


def test_rightmove_email_property_details_empty_alerts(tmp_path) -> None:
    cache = MagicMock()
    cache.data_dir = str(tmp_path)

    mock_client = MagicMock()
    mock_client.get_property_details = AsyncMock(return_value=MagicMock())

    with patch(
        "flathunt.defs.rightmove_email.property_details.rightmove.api.Rightmove",
        return_value=mock_client,
    ):
        result = asyncio.run(
            cast(
                Coroutine[
                    Any, Any, dict[str, rightmove.models.PropertyDetailsFetchResult]
                ],
                rightmove_email_property_details(
                    context=dg.build_asset_context(),
                    cache=cache,
                    rightmove_property_alerts=[],
                ),
            )
        )

    assert result == {}
    mock_client.get_property_details.assert_not_awaited()


def test_rightmove_email_property_details_confirmed_delisted(tmp_path) -> None:
    """A 404/410 response marks the listing confirmed-delisted, not just failed."""
    alerts = [
        RightmovePropertyAlert(
            message_id="msg-1",
            subject="New Rightmove properties",
            received_at=datetime(2026, 5, 24, 9, 0, 0),
            properties=[_make_prop("1")],
        )
    ]

    cache = MagicMock()
    cache.data_dir = str(tmp_path)

    request = httpx.Request("GET", "https://www.rightmove.co.uk/properties/1")
    response = httpx.Response(410, request=request)
    error = httpx.HTTPStatusError("410 Gone", request=request, response=response)

    mock_client = MagicMock()
    mock_client.get_property_details = AsyncMock(side_effect=error)

    with patch(
        "flathunt.defs.rightmove_email.property_details.rightmove.api.Rightmove",
        return_value=mock_client,
    ):
        result = asyncio.run(
            cast(
                Coroutine[
                    Any, Any, dict[str, rightmove.models.PropertyDetailsFetchResult]
                ],
                rightmove_email_property_details(
                    context=dg.build_asset_context(),
                    cache=cache,
                    rightmove_property_alerts=alerts,
                ),
            )
        )

    assert result["1"].is_delisted is True
    assert result["1"].details is None


def test_rightmove_email_property_details_transient_failure_not_delisted(
    tmp_path,
) -> None:
    """A non-404/410 failure (timeout, 5xx, parse error) must NOT be treated as
    confirmed-delisted -- that would silently drop listings on e.g. a parser
    regression or rate-limiting, rather than surfacing it."""
    alerts = [
        RightmovePropertyAlert(
            message_id="msg-1",
            subject="New Rightmove properties",
            received_at=datetime(2026, 5, 24, 9, 0, 0),
            properties=[_make_prop("1")],
        )
    ]

    cache = MagicMock()
    cache.data_dir = str(tmp_path)

    mock_client = MagicMock()
    mock_client.get_property_details = AsyncMock(
        side_effect=httpx.ConnectTimeout("timed out")
    )

    with patch(
        "flathunt.defs.rightmove_email.property_details.rightmove.api.Rightmove",
        return_value=mock_client,
    ):
        result = asyncio.run(
            cast(
                Coroutine[
                    Any, Any, dict[str, rightmove.models.PropertyDetailsFetchResult]
                ],
                rightmove_email_property_details(
                    context=dg.build_asset_context(),
                    cache=cache,
                    rightmove_property_alerts=alerts,
                ),
            )
        )

    assert result["1"].is_delisted is False
    assert result["1"].details is None


_DAY = 24 * 3600


def _http_error(status: int) -> httpx.HTTPStatusError:
    request = httpx.Request("GET", "https://www.rightmove.co.uk/properties/1")
    return httpx.HTTPStatusError(
        str(status), request=request, response=httpx.Response(status, request=request)
    )


def _run_one(
    tmp_path, side_effect: Any
) -> tuple[rightmove.models.PropertyDetailsFetchResult, dict[str, Any], AsyncMock]:
    """Run the asset for listing '1'; return (its result, metadata, fetch)."""
    alert = RightmovePropertyAlert(
        message_id="msg-1",
        subject="New Rightmove properties",
        received_at=datetime(2026, 5, 24, 9, 0, 0),
        properties=[_make_prop("1")],
    )
    cache = MagicMock()
    cache.data_dir = str(tmp_path)
    client = MagicMock()
    client.get_property_details = AsyncMock(side_effect=side_effect)
    context = dg.build_asset_context()
    with patch("rightmove.api.Rightmove", return_value=client):
        result = asyncio.run(
            cast(
                Coroutine[
                    Any, Any, dict[str, rightmove.models.PropertyDetailsFetchResult]
                ],
                rightmove_email_property_details(
                    context=context, cache=cache, rightmove_property_alerts=[alert]
                ),
            )
        )
    return (
        result["1"],
        dict(context.get_output_metadata("result") or {}),
        client.get_property_details,
    )


@pytest.mark.parametrize("status", [404, 410])
def test_rightmove_email_property_details_delisted_is_not_cached(
    tmp_path, status: int
) -> None:
    result, metadata, _ = _run_one(tmp_path, _http_error(status))

    assert result.is_delisted is True
    assert metadata == {
        "alert_count": 1,
        "total_count": 1,
        "cache_hit_count": 0,
        "fetched_count": 0,
        "failed_count": 0,
        "delisted_count": 1,
    }

    _, _, fetch = _run_one(tmp_path, [_make_details("1")])
    assert fetch.await_count == 1


@pytest.mark.parametrize(
    "error",
    [
        _http_error(403),
        _http_error(500),
        httpx.ConnectTimeout("timed out"),
        ValueError("no PAGE_MODEL in page"),
    ],
    ids=["403", "500", "timeout", "parse-error"],
)
def test_rightmove_email_property_details_failures_are_empty_and_not_cached(
    tmp_path, error: Exception
) -> None:
    result, metadata, _ = _run_one(tmp_path, error)

    assert result == rightmove.models.PropertyDetailsFetchResult()
    assert metadata["failed_count"] == 1
    assert metadata["delisted_count"] == 0

    retried, _, fetch = _run_one(tmp_path, [_make_details("1")])
    assert fetch.await_count == 1
    assert retried.details is not None


def test_rightmove_email_property_details_cached_for_seven_days(tmp_path) -> None:
    _run_one(tmp_path, [_make_details("1")])
    now = time.time()

    with patch("flathunt.storage.cache.time.time", return_value=now + 6.9 * _DAY):
        result, metadata, fetch = _run_one(tmp_path, [])
    fetch.assert_not_awaited()
    assert result.details is not None
    assert metadata["cache_hit_count"] == 1

    with patch("flathunt.storage.cache.time.time", return_value=now + 7.1 * _DAY):
        _, metadata, fetch = _run_one(tmp_path, [_make_details("1")])
    assert fetch.await_count == 1
    assert metadata["fetched_count"] == 1
