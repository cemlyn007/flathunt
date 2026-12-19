"""How the client tells a removed listing from a page it merely could not read.

Playwright is faked: nothing here talks to Zoopla. What the real site answers for
a removed listing is an assumption that these tests cannot check.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from zoopla.client import ListingRemovedError, ZooplaClient

_URL = "https://www.zoopla.co.uk/for-sale/details/73024330/"
_SEARCH = "https://www.zoopla.co.uk/for-sale/property/london/"


async def _fetch(
    *,
    status: int | None = 200,
    final_url: str = _URL,
    title: str = "2 bed flat for sale",
    goto_error: Exception | None = None,
) -> tuple[str, MagicMock]:
    """Load one page; return how it ended and the parser's mock."""
    page = MagicMock()
    page.url = final_url
    response = None
    if status is not None:
        response = MagicMock(status=status, ok=200 <= status <= 299)
    page.goto = AsyncMock(return_value=response, side_effect=goto_error)
    page.title = AsyncMock(return_value=title)
    page.wait_for_function = AsyncMock(side_effect=PlaywrightTimeoutError("no data"))
    page.content = AsyncMock(return_value="<html></html>")
    page.close = AsyncMock()
    context = MagicMock()
    context.new_page = AsyncMock(return_value=page)
    context.add_init_script = AsyncMock()
    context.close = AsyncMock()

    client = ZooplaClient()
    client._browser = MagicMock(new_context=AsyncMock(return_value=context))
    with patch("zoopla.client.parse_zoopla_listing_html") as parse:
        try:
            await client.get_listing_detail(_URL)
        except ListingRemovedError:
            outcome = "removed"
        else:
            outcome = "parsed"
        finally:
            page.close.assert_awaited_once()
            context.close.assert_awaited_once()
    return outcome, parse


@pytest.mark.parametrize("status", [404, 410])
async def test_gone_status_is_a_removal(status: int) -> None:
    outcome, parse = await _fetch(status=status)

    assert outcome == "removed"
    parse.assert_not_called()


@pytest.mark.parametrize(
    "final_url",
    [
        _SEARCH,
        "https://www.zoopla.co.uk/",
        # Another listing, whose ID merely contains this one's.
        "https://www.zoopla.co.uk/for-sale/details/173024330/",
    ],
)
async def test_redirect_away_from_the_listing_is_a_removal(final_url: str) -> None:
    """It is recognised before parsing, which might not fail on the other page."""
    outcome, parse = await _fetch(final_url=final_url)

    assert outcome == "removed"
    parse.assert_not_called()


@pytest.mark.parametrize(
    "final_url",
    [
        _URL,
        "https://www.zoopla.co.uk/new-homes/details/73024330/",
        "https://www.zoopla.co.uk/for-sale/details/73024330?utm_source=x",
    ],
)
async def test_another_form_of_the_listings_url_is_still_live(final_url: str) -> None:
    assert (await _fetch(final_url=final_url))[0] == "parsed"


@pytest.mark.parametrize("status", [403, 429, 500, 503])
@pytest.mark.parametrize("final_url", [_URL, _SEARCH])
async def test_other_error_status_is_not_a_removal(status: int, final_url: str) -> None:
    assert (await _fetch(status=status, final_url=final_url))[0] == "parsed"


@pytest.mark.parametrize("status", [200, 403, 404])
async def test_bot_wall_is_not_a_removal(status: int) -> None:
    """Whatever status it carries and wherever it redirects to."""
    outcome, _ = await _fetch(
        status=status, final_url=_SEARCH, title="Just a moment..."
    )

    assert outcome == "parsed"


async def test_redirect_to_another_site_is_not_a_removal() -> None:
    outcome, _ = await _fetch(final_url="https://challenges.example.com/check")

    assert outcome == "parsed"


async def test_missing_response_is_not_a_removal() -> None:
    assert (await _fetch(status=None))[0] == "parsed"


@pytest.mark.parametrize(
    "error", [PlaywrightTimeoutError("timed out"), PlaywrightError("net::ERR_FAILED")]
)
async def test_failed_load_raises_as_it_is(error: PlaywrightError) -> None:
    with pytest.raises(type(error), match=error.message):
        await _fetch(goto_error=error)
