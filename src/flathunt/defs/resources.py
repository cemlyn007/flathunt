from pathlib import Path
from typing import Literal

import dagster as dg
from pydantic import Field

from flathunt.commute.coords import CommuteDest
from flathunt.defs.config import CommuteDestConfig

_DEFAULT_CACHE_DIR = str(Path(__file__).resolve().parent.parent.parent.parent / "cache")


class TflResource(dg.ConfigurableResource):
    api_key: str = dg.EnvVar("FLATHUNT__TFL_API_KEY")


class CacheResource(dg.ConfigurableResource):
    data_dir: str = _DEFAULT_CACHE_DIR


class QueriesResource(dg.ConfigurableResource):
    queries: list[CommuteDestConfig] = Field(default_factory=list)

    def commute_dests(self) -> list[CommuteDest]:
        """Return the configured destinations as plain ``CommuteDest`` values."""
        return [
            CommuteDest(lon=q.lon, lat=q.lat, max_duration=q.max_duration)
            for q in self.queries
        ]


class SmtpResource(dg.ConfigurableResource):
    host: str = dg.EnvVar("FLATHUNT__SMTP_HOST")
    port: int = 587
    username: str = dg.EnvVar("FLATHUNT__SMTP_USERNAME")
    password: str = dg.EnvVar("FLATHUNT__SMTP_PASSWORD")
    from_address: str = dg.EnvVar("FLATHUNT__SMTP_FROM")
    to_addresses: list[str] = Field(default_factory=list)


class ImapResource(dg.ConfigurableResource):
    host: str = dg.EnvVar("FLATHUNT__IMAP_HOST")
    port: int = 993
    username: str = dg.EnvVar("FLATHUNT__IMAP_USERNAME")
    password: str = dg.EnvVar("FLATHUNT__IMAP_PASSWORD")
    mailbox: str = "[Gmail]/All Mail"


class ZooplaResource(dg.ConfigurableResource):
    """Playwright timeouts for fetching Zoopla listing detail pages.

    These defaults suit a desktop x86 machine. Slower hardware (a Raspberry Pi,
    say) needs larger values: Chromium is slower to start and Zoopla's RSC
    payload slower to hydrate, so the stock timeouts can expire before the
    listing data lands and the page is written off as unparsed. Raise them in
    ``resources.yaml`` under a ``zoopla:`` key rather than editing here, since
    that file is per-machine.

    Note the ceiling cuts both ways: a bot-walled page that dodges the title
    check burns ``data_ready_timeout_ms`` in full before giving up, so raising
    it also raises the cost of every page Zoopla refuses to serve.
    """

    page_load_timeout_ms: int = 30_000
    data_ready_timeout_ms: int = 25_000


class SearchCriteriaResource(dg.ConfigurableResource):
    channel: Literal["RENT", "BUY"] = "BUY"
    min_budget: float = 400_000
    max_budget: float = 775_000
    has_floorplans: bool = True
    has_images: bool = True
    min_square_meters: float = 75.0
    exclude_below_ground: bool = True
