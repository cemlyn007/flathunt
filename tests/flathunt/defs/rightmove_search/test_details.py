"""Fetch rules of the ``rightmove_property_details`` asset."""

import time
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock, patch

import dagster as dg
import httpx
import pytest

import rightmove.models
from flathunt.commute.matching import MatchedProperty
from flathunt.defs.rightmove_search.details import rightmove_property_details
from flathunt.listings.model import Listing
from tests.rightmove.payloads import living_costs

_DAY = 24 * 3600


def _details(listing_id: str) -> rightmove.models.PropertyDetails:
    return rightmove.models.PropertyDetails.model_validate({
        "id": listing_id,
        "livingCosts": living_costs(),
    })


def _candidate(listing_id: int) -> Listing:
    return Listing(
        id=listing_id,
        source="rightmove",
        display_address="1 Test Street",
        property_url=f"/properties/{listing_id}#/?channel=RES_BUY",
    )


def _http_error(status: int) -> httpx.HTTPStatusError:
    request = httpx.Request("GET", "https://www.rightmove.co.uk/properties/1")
    return httpx.HTTPStatusError(
        str(status), request=request, response=httpx.Response(status, request=request)
    )


def _run(
    tmp_path,
    side_effect: Any,
    *,
    matched_ids: tuple[int, ...] = (1,),
    candidate_ids: tuple[int, ...] = (1,),
) -> tuple[
    dict[int, rightmove.models.PropertyDetailsFetchResult], dict[str, Any], AsyncMock
]:
    """Run the asset against a fake Rightmove; return (result, metadata, fetch)."""
    cache = MagicMock()
    cache.data_dir = str(tmp_path)
    client = MagicMock()
    client.get_property_details = AsyncMock(side_effect=side_effect)
    context = dg.build_asset_context()
    with patch("rightmove.api.Rightmove", return_value=client):
        result = rightmove_property_details(
            context=context,
            cache=cache,
            matched_property_ids=[
                MatchedProperty(property_id=i, commute_durations=[20])
                for i in matched_ids
            ],
            candidate_properties=[_candidate(i) for i in candidate_ids],
        )
    return (
        cast(dict[int, rightmove.models.PropertyDetailsFetchResult], result),
        dict(context.get_output_metadata("result") or {}),
        client.get_property_details,
    )


def test_fetches_each_matched_property_by_its_own_url(tmp_path) -> None:
    result, metadata, fetch = _run(
        tmp_path,
        [_details("1"), _details("2")],
        matched_ids=(1, 2),
        candidate_ids=(1, 2, 3),
    )

    assert {k: v.details.id for k, v in result.items() if v.details} == {
        1: "1",
        2: "2",
    }
    assert [call.args for call in fetch.await_args_list] == [
        ("/properties/1#/?channel=RES_BUY",),
        ("/properties/2#/?channel=RES_BUY",),
    ]
    assert metadata == {
        "total_count": 2,
        "cache_hit_count": 0,
        "fetched_count": 2,
        "failed_count": 0,
        "delisted_count": 0,
    }


def test_no_matched_properties_fetches_nothing(tmp_path) -> None:
    result, metadata, fetch = _run(tmp_path, [], matched_ids=())

    assert result == {}
    fetch.assert_not_awaited()
    assert metadata == {
        "total_count": 0,
        "cache_hit_count": 0,
        "fetched_count": 0,
        "failed_count": 0,
        "delisted_count": 0,
    }


def test_matched_property_without_candidate_is_empty_and_not_fetched(tmp_path) -> None:
    result, metadata, fetch = _run(
        tmp_path, [_details("2")], matched_ids=(1, 2), candidate_ids=(2,)
    )

    assert list(result) == [1, 2]
    assert result[1] == rightmove.models.PropertyDetailsFetchResult()
    assert fetch.await_count == 1
    assert metadata["total_count"] == 2
    assert metadata["failed_count"] == 0


@pytest.mark.parametrize("status", [404, 410])
def test_confirmed_delisted_is_not_cached(tmp_path, status: int) -> None:
    result, metadata, _ = _run(tmp_path, _http_error(status))

    assert result[1].is_delisted is True
    assert result[1].details is None
    assert metadata["delisted_count"] == 1
    assert metadata["failed_count"] == 0

    _, _, fetch = _run(tmp_path, [_details("1")])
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
def test_other_failures_are_empty_and_not_cached(tmp_path, error: Exception) -> None:
    result, metadata, _ = _run(tmp_path, error)

    assert result[1] == rightmove.models.PropertyDetailsFetchResult()
    assert metadata["failed_count"] == 1
    assert metadata["delisted_count"] == 0

    retried, _, fetch = _run(tmp_path, [_details("1")])
    assert fetch.await_count == 1
    assert retried[1].details is not None


def test_cached_page_is_reused_for_seven_days(tmp_path) -> None:
    _run(tmp_path, [_details("1")])
    now = time.time()

    with patch("flathunt.storage.cache.time.time", return_value=now + 6.9 * _DAY):
        result, metadata, fetch = _run(tmp_path, [])
    fetch.assert_not_awaited()
    assert result[1].details is not None
    assert metadata["cache_hit_count"] == 1

    with patch("flathunt.storage.cache.time.time", return_value=now + 7.1 * _DAY):
        _, metadata, fetch = _run(tmp_path, [_details("1")])
    assert fetch.await_count == 1
    assert metadata["fetched_count"] == 1
