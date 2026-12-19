import logging
import re
from urllib.parse import urlsplit

from playwright.async_api import (
    Browser,
    BrowserContext,
    Response,
    async_playwright,
)
from playwright.async_api import (
    TimeoutError as PlaywrightTimeoutError,
)

from zoopla.listing_id import extract_listing_id
from zoopla.listing_parser import parse_zoopla_listing_html
from zoopla.models import ZooplaListingDetail

logger = logging.getLogger(__name__)

__all__ = ["ListingRemovedError", "ZooplaClient"]

_STEALTH_JS = """
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
Object.defineProperty(navigator, 'plugins', {get: () => [1,2,3]});
Object.defineProperty(navigator, 'languages', {get: () => ['en-GB', 'en']});
window.chrome = {runtime: {}};
"""

_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

# Resolves once the RSC chunk that the parser scans for (outcode + coordinates)
# is in the DOM. Both keywords appear in the same script regardless of JSON
# escaping, since textContent returns the raw script source. Anchoring on
# `outcode` (not `uprn`) matches the parser: new-build (/new-homes/) listings
# carry no uprn, so a uprn-gated wait always ran to the full timeout for them.
_DATA_READY_PREDICATE = """
() => Array.from(document.scripts).some(s => {
    const t = s.textContent || '';
    return t.includes('coordinates') && t.includes('outcode');
})
"""

# Substrings (case-insensitive) seen in the <title> of Cloudflare / bot-wall
# interstitials. When matched we skip the data-ready wait — the listing payload
# will never arrive, so burning the full timeout helps no-one.
_BOT_WALL_TITLE_MARKERS = (
    "just a moment",
    "attention required",
    "sorry, you have been blocked",
)


_REMOVED_STATUS_CODES = frozenset({404, 410})


class ListingRemovedError(Exception):
    """Zoopla confirmed that the listing no longer exists."""


def _removal_reason(
    requested_url: str, final_url: str, response: Response | None
) -> str | None:
    """Say why the loaded page shows that the listing is gone, or return None.

    Zoopla answers 404 or 410, or redirects to one of its other pages, such as a
    search. Any other error status says nothing about the listing. Neither does
    a redirect away from Zoopla, or to another form of the listing's own URL.
    """
    if response is not None:
        if response.status in _REMOVED_STATUS_CODES:
            return f"status {response.status}"
        if not response.ok:
            return None
    host = urlsplit(final_url).hostname or ""
    listing_id = extract_listing_id(requested_url)
    if (
        listing_id is not None
        and (host == "zoopla.co.uk" or host.endswith(".zoopla.co.uk"))
        and listing_id not in re.findall(r"\d+", final_url)
    ):
        return f"redirected to {final_url}"
    return None


class ZooplaClient:
    """Async client for fetching Zoopla listing detail pages.

    Usage::

        async with ZooplaClient() as client:
            detail = await client.get_listing_detail(url)
    """

    def __init__(
        self, page_load_timeout_ms: int = 30_000, data_ready_timeout_ms: int = 25_000
    ) -> None:
        self._page_load_timeout_ms = page_load_timeout_ms
        self._data_ready_timeout_ms = data_ready_timeout_ms
        self._playwright = None
        self._browser: Browser | None = None

    async def __aenter__(self) -> "ZooplaClient":
        self._playwright = await async_playwright().start()
        # headless=True resolves to the chromium-headless-shell binary, which is
        # the only Chromium the image installs (see --only-shell in the
        # Dockerfile). Passing channel="chromium" here would ask for the full
        # browser and fail at launch.
        self._browser = await self._playwright.chromium.launch(headless=True)
        return self

    async def __aexit__(self, *args: object) -> None:
        if self._browser is not None:
            try:
                await self._browser.close()
            except Exception:
                logger.exception("Error closing Playwright browser")
            finally:
                self._browser = None
        if self._playwright is not None:
            try:
                await self._playwright.stop()
            except Exception:
                logger.exception("Error stopping Playwright")
            finally:
                self._playwright = None

    async def _new_context(self) -> BrowserContext:
        if self._browser is None:
            raise RuntimeError(
                "Browser not started; use ZooplaClient as an async context manager."
            )
        context = await self._browser.new_context(
            user_agent=_USER_AGENT,
            locale="en-GB",
            viewport={"width": 1280, "height": 800},
        )
        await context.add_init_script(_STEALTH_JS)
        return context

    async def get_listing_detail(self, url: str) -> ZooplaListingDetail:
        """Fetch and parse a Zoopla property listing page.

        Each call uses a fresh ``BrowserContext`` (cookies, storage, and
        fingerprint state). Reusing one context across multiple fetches
        causes Zoopla/Cloudflare to flag the session after the first request
        and stall the RSC payload on every subsequent navigation.

        Args:
            url: Any Zoopla listing URL (query parameters are stripped).

        Returns:
            A ``ZooplaListingDetail`` parsed from the page.

        Raises:
            ListingRemovedError: If Zoopla confirmed that the listing is gone. A
                bot wall, a timeout or any other error status does not count.
        """
        if self._browser is None:
            raise RuntimeError("Client not started; use as an async context manager")

        clean_url = url.split("?")[0].rstrip("/") + "/"
        logger.debug("Fetching %s", clean_url)

        context = await self._new_context()
        try:
            page = await context.new_page()
            try:
                response = await page.goto(
                    clean_url,
                    wait_until="domcontentloaded",
                    timeout=self._page_load_timeout_ms,
                )
                title = (await page.title()) or ""
                if any(m in title.lower() for m in _BOT_WALL_TITLE_MARKERS):
                    logger.warning(
                        "Bot wall detected for %s (title=%r); skipping data-ready wait.",
                        clean_url,
                        title,
                    )
                elif reason := _removal_reason(clean_url, page.url, response):
                    raise ListingRemovedError(f"{clean_url}: {reason}")
                else:
                    try:
                        await page.wait_for_function(
                            _DATA_READY_PREDICATE,
                            timeout=self._data_ready_timeout_ms,
                        )
                    except PlaywrightTimeoutError:
                        logger.warning(
                            "Zoopla page %s did not surface listing payload within %dms; "
                            "parsing whatever is present.",
                            clean_url,
                            self._data_ready_timeout_ms,
                        )
                html = await page.content()
            finally:
                await page.close()
        finally:
            try:
                await context.close()
            except Exception:
                logger.exception("Error closing Playwright context")

        logger.debug("Fetched %d bytes from %s", len(html), clean_url)
        return parse_zoopla_listing_html(html, clean_url)
