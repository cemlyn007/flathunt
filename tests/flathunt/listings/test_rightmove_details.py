"""Direct tests of the shared Rightmove detail-page fetch."""

import asyncio
import logging
import time
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

import rightmove.models
from flathunt.listings.rightmove_details import fetch_property_details
from tests.rightmove.payloads import living_costs

_DAY = 24 * 3600


def _details(listing_id: str) -> rightmove.models.PropertyDetails:
    return rightmove.models.PropertyDetails.model_validate({
        "id": listing_id,
        "livingCosts": living_costs(),
    })


def _client(side_effect: Any) -> MagicMock:
    client = MagicMock()
    client.get_property_details = AsyncMock(side_effect=side_effect)
    return client


def _http_error(status: int) -> httpx.HTTPStatusError:
    request = httpx.Request("GET", "https://www.rightmove.co.uk/properties/1")
    return httpx.HTTPStatusError(
        str(status), request=request, response=httpx.Response(status, request=request)
    )


async def test_one_result_per_listing_with_matching_counts(tmp_path) -> None:
    await fetch_property_details(
        {1: "/1"}, client=_client([_details("1")]), data_dir=tmp_path
    )

    client = _client([_details("2"), _http_error(404), _http_error(500)])
    report = await fetch_property_details(
        {1: "/1", 2: "/2", 3: "/3", 4: "/4"}, client=client, data_dir=tmp_path
    )

    assert [c.args for c in client.get_property_details.await_args_list] == [
        ("/2",),
        ("/3",),
        ("/4",),
    ]
    fetch_result = rightmove.models.PropertyDetailsFetchResult
    assert list(report.results) == [1, 2, 3, 4]
    assert report.results == {
        1: fetch_result(details=_details("1")),
        2: fetch_result(details=_details("2")),
        3: fetch_result(is_delisted=True),
        4: fetch_result(),
    }
    assert report.counts() == {
        "cache_hit_count": 1,
        "fetched_count": 1,
        "failed_count": 1,
        "delisted_count": 1,
    }


async def test_no_listings_leaves_the_cache_directory_alone(tmp_path) -> None:
    client = _client([])
    report = await fetch_property_details({}, client=client, data_dir=tmp_path)

    assert report.results == {}
    assert set(report.counts().values()) == {0}
    client.get_property_details.assert_not_awaited()
    assert list(tmp_path.iterdir()) == []


async def test_integer_and_string_ids_share_a_cache_entry(tmp_path) -> None:
    await fetch_property_details(
        {123: "/123"}, client=_client([_details("123")]), data_dir=tmp_path
    )
    client = _client([])
    report = await fetch_property_details(
        {"123": "/123"}, client=client, data_dir=tmp_path
    )

    client.get_property_details.assert_not_awaited()
    assert report.results["123"].details == _details("123")


@pytest.mark.parametrize(
    "error",
    [
        _http_error(404),
        _http_error(410),
        _http_error(429),
        httpx.ConnectTimeout("timed out"),
        ValueError("no PAGE_MODEL in page"),
    ],
    ids=["404", "410", "429", "timeout", "parse-error"],
)
async def test_only_parsed_pages_are_cached(tmp_path, error: Exception) -> None:
    await fetch_property_details({1: "/1"}, client=_client(error), data_dir=tmp_path)

    client = _client([_details("1")])
    report = await fetch_property_details({1: "/1"}, client=client, data_dir=tmp_path)
    assert client.get_property_details.await_count == 1
    assert report.fetched_count == 1


@pytest.mark.parametrize(("age_days", "fetches"), [(6.9, 0), (7.1, 1)])
async def test_pages_are_cached_for_seven_days(
    tmp_path, age_days: float, fetches: int
) -> None:
    await fetch_property_details(
        {1: "/1"}, client=_client([_details("1")]), data_dir=tmp_path
    )
    client = _client([_details("1")])
    later = time.time() + age_days * _DAY
    with patch("flathunt.storage.cache.time.time", return_value=later):
        await fetch_property_details({1: "/1"}, client=client, data_dir=tmp_path)
    assert client.get_property_details.await_count == fetches


async def test_pages_are_fetched_one_at_a_time(tmp_path) -> None:
    in_flight = 0
    most_in_flight = 0

    async def _fetch(url: str) -> rightmove.models.PropertyDetails:
        nonlocal in_flight, most_in_flight
        in_flight += 1
        most_in_flight = max(most_in_flight, in_flight)
        await asyncio.sleep(0)
        in_flight -= 1
        return _details(url.removeprefix("/"))

    report = await fetch_property_details(
        {i: f"/{i}" for i in range(5)}, client=_client(_fetch), data_dir=tmp_path
    )
    assert report.fetched_count == 5
    assert most_in_flight == 1


async def test_failures_go_to_the_given_logger(tmp_path, caplog) -> None:
    log = logging.getLogger("test.rightmove_details")
    with caplog.at_level(logging.ERROR, logger=log.name):
        await fetch_property_details(
            {1: "/1"}, client=_client(_http_error(500)), data_dir=tmp_path, log=log
        )
    assert [(r.name, r.exc_info is not None) for r in caplog.records] == [
        (log.name, True)
    ]
