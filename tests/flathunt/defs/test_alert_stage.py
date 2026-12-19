"""What both alert-email stages promise Dagster, the mailbox and the ledger.

Every test runs for both sites. Only the IMAP connection is faked, so nothing
here depends on how the sites share their code, and nothing talks to a mailbox.
"""

import hashlib
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest.mock import patch

import dagster as dg
import pytest

import flathunt.defs.rightmove_email.alerts as rightmove_alerts
import flathunt.defs.zoopla.alerts as zoopla_alerts
import rightmove.email_models
import rightmove.email_parser
import zoopla.alert_parser
import zoopla.listing_id
import zoopla.models
from flathunt.defs.guards import open_guard_store
from flathunt.defs.resources import CacheResource, ImapResource
from flathunt.storage.parse_guard import source_fingerprint

_TESTS = Path(__file__).parent.parent.parent


@dataclass(frozen=True)
class _Site:
    name: str
    group: str
    job: str
    sender: str
    asset: Any
    sensor: Any
    checks: tuple[Any, ...]
    parser_modules: tuple[ModuleType, ...]
    eml: Path
    # Fields an unreadable email's stand-in has only on this site.
    stand_in_extras: dict[str, Any] = field(default_factory=dict)

    @property
    def asset_name(self) -> str:
        return f"{self.name}_property_alerts"


_SITES = [
    _Site(
        name="zoopla",
        group="zoopla",
        job="zoopla",
        sender="propertyalerts",
        asset=zoopla_alerts.zoopla_property_alerts,
        sensor=zoopla_alerts.zoopla_email_sensor,
        checks=(
            zoopla_alerts.zoopla_alerts_fully_parsed,
            zoopla_alerts.zoopla_alerts_yield_listings,
        ),
        parser_modules=(zoopla.alert_parser, zoopla.listing_id, zoopla.models),
        eml=_TESTS / "zoopla" / "fixtures" / "price_reduced_7_properties.eml",
        stand_in_extras={
            "alert_type": zoopla.models.AlertType.NEW_LISTING,
            "linked_listing_count": 0,
        },
    ),
    _Site(
        name="rightmove",
        group="rightmove_email",
        job="rightmove_email",
        sender="alert.rightmove.co.uk",
        asset=rightmove_alerts.rightmove_property_alerts,
        sensor=rightmove_alerts.rightmove_email_sensor,
        checks=(
            rightmove_alerts.rightmove_alerts_fully_parsed,
            rightmove_alerts.rightmove_alerts_yield_listings,
        ),
        parser_modules=(rightmove.email_parser, rightmove.email_models),
        eml=_TESTS
        / "rightmove"
        / "fixtures"
        / "Cemlyn, we've found you 15 properties in London.eml",
        stand_in_extras={"linked_listing_ids": []},
    ),
]


class _ImapServer:
    """Stands in for ``imaplib.IMAP4_SSL`` and the mailbox behind it."""

    def __init__(self) -> None:
        self.emails: dict[str, tuple[str, bytes]] = {}
        self.seen: set[str] = set()
        self.unread_searches: list[str] = []
        self.connections: list[tuple[str, int]] = []
        self.selected: list[str] = []
        self.fetch_status = "OK"
        # Called with the UIDs just before they are marked as seen.
        self.on_mark_seen: Any = lambda uids: None

    def add(self, message_id: str, raw_bytes: bytes) -> str:
        uid = str(100 + len(self.emails))
        header = f"Message-ID: {message_id}\r\n".encode()
        self.emails[uid] = (message_id, header + raw_bytes)
        return uid

    def __call__(self, host: str, port: int) -> "_ImapServer":
        self.connections.append((host, port))
        return self

    def login(self, username: str, password: str) -> None: ...

    def select(self, mailbox: str, readonly: bool) -> None:
        self.selected.append(mailbox)

    def close(self) -> None: ...

    def logout(self) -> None: ...

    def uid(self, command: str, *args: str) -> tuple[str, list[Any]]:
        if command == "SEARCH" and args[0] == "UNSEEN":
            self.unread_searches.append(args[1])
            found = [uid for uid in self.emails if uid not in self.seen]
            return "OK", [" ".join(found).encode()]
        if command == "SEARCH":
            found = [uid for uid, (mid, _) in self.emails.items() if mid == args[-1]]
            return "OK", [" ".join(found).encode()]
        if command == "FETCH":
            parts: list[Any] = []
            for uid in args[0].split(","):
                parts += [(f"1 (UID {uid} RFC822".encode(), self.emails[uid][1]), b")"]
            return self.fetch_status, parts
        if command == "STORE":
            uids = args[0].split(",")
            self.on_mark_seen(uids)
            self.seen |= set(uids)
            return "OK", [b""]
        raise NotImplementedError(command)


@pytest.fixture(params=_SITES, ids=lambda site: site.name)
def site(request: pytest.FixtureRequest) -> _Site:
    return request.param


@pytest.fixture
def server() -> Iterator[_ImapServer]:
    fake = _ImapServer()
    with patch("flathunt.sources.alert_inbox.imaplib.IMAP4_SSL", fake):
        yield fake


@pytest.fixture
def cache(tmp_path: Path) -> CacheResource:
    return CacheResource(data_dir=str(tmp_path))


@pytest.fixture
def imap() -> ImapResource:
    return ImapResource(
        host="imap.example.com", port=1993, username="user", password="pass"
    )


def _tick(
    site: _Site, imap: ImapResource, cache: CacheResource, cursor: str | None = None
) -> dg.SensorResult:
    ctx = dg.build_sensor_context(
        cursor=cursor, resources={"imap": imap, "cache": cache}
    )
    return site.sensor(ctx, imap=imap, cache=cache)


def _materialize(
    site: _Site, imap: ImapResource, cache: CacheResource, message_ids: list[str]
) -> dg.ExecuteInProcessResult:
    with dg.DagsterInstance.ephemeral() as instance:
        return dg.materialize(
            [site.asset],
            instance=instance,
            resources={"imap": imap, "cache": cache},
            run_config={
                "ops": {site.asset_name: {"config": {"message_ids": message_ids}}}
            },
            raise_on_error=False,
        )


def _metadata(result: dg.ExecuteInProcessResult) -> dict[str, Any]:
    (event,) = result.get_asset_materialization_events()
    return {
        name: value.value
        for name, value in event.materialization.metadata.items()
        if name.endswith("_count")
    }


def _tracked(cache: CacheResource, source: str) -> dict[str, str | None]:
    """The emails on the ledger, with the parser each was last queued for."""
    with open_guard_store(cache) as store:
        return {e.message_id: e.parser_fingerprint for e in store.tracked(source)}


# ---------------------------------------------------------------------------
# Definitions
# ---------------------------------------------------------------------------


def test_definitions_keep_their_names_and_schedule(site: _Site) -> None:
    key = dg.AssetKey(site.asset_name)
    assert site.asset.key == key
    assert site.asset.op.name == site.asset_name
    assert site.asset.group_names_by_key == {key: site.group}

    assert [c.check_key for c in site.checks] == [
        dg.AssetCheckKey(key, f"{site.name}_alerts_fully_parsed"),
        dg.AssetCheckKey(key, f"{site.name}_alerts_yield_listings"),
    ]

    assert site.sensor.name == f"{site.name}_email_sensor"
    assert site.sensor.job_name == site.job
    assert site.sensor.minimum_interval_seconds == 300
    assert site.sensor.default_status == dg.DefaultSensorStatus.RUNNING


# ---------------------------------------------------------------------------
# Sensor
# ---------------------------------------------------------------------------


def test_sensor_queues_one_run_for_all_unread_emails(
    site: _Site, server: _ImapServer, imap: ImapResource, cache: CacheResource
) -> None:
    # Given  two unread emails, not in the order their IDs sort in
    ids = ["<b@example.com>", "<a@example.com>"]
    uids = [server.add(message_id, site.eml.read_bytes()) for message_id in ids]

    # When   the sensor ticks
    result = _tick(site, imap, cache, cursor="123.0")

    # Then   one run is requested for both. The run key, config and tags are all
    #        read from stored runs, by Dagster or by unmark_failed_email_runs.py
    (request,) = result.run_requests or []
    assert request.run_key == hashlib.sha256("|".join(sorted(ids)).encode()).hexdigest()
    assert request.run_config["ops"] == {
        site.asset_name: {"config": {"message_ids": ids}}
    }
    assert request.tags == {
        f"{site.name}/batch_size": "2",
        f"{site.name}/retried_count": "0",
    }
    assert result.cursor == "123.0"

    # and the emails were found by this site's sender and are now read
    assert server.unread_searches == [f'FROM "{site.sender}"']
    assert server.seen == set(uids)
    assert server.connections == [("imap.example.com", 1993)]
    assert server.selected == ['"[Gmail]/All Mail"']


@pytest.mark.parametrize("cursor", [None, "123.0"])
def test_sensor_with_nothing_to_do_keeps_its_cursor(
    site: _Site,
    server: _ImapServer,
    imap: ImapResource,
    cache: CacheResource,
    cursor: str | None,
) -> None:
    result = _tick(site, imap, cache, cursor=cursor)

    assert result.run_requests == []
    assert result.cursor == cursor


def test_sensor_stores_when_it_last_queued_kept_emails(
    site: _Site, server: _ImapServer, imap: ImapResource, cache: CacheResource
) -> None:
    # Given  an email kept because an older parser could not read it
    with open_guard_store(cache) as store:
        store.mark_queued(site.name, ["<kept@example.com>"], "older-parser", 1.0)

    # When   the sensor ticks with no unread email
    result = _tick(site, imap, cache)

    # Then   the kept email is queued, and the cursor records when
    (request,) = result.run_requests or []
    assert request.tags == {
        f"{site.name}/batch_size": "1",
        f"{site.name}/retried_count": "1",
    }
    assert result.cursor is not None
    assert float(result.cursor) > 1.0


def test_emails_are_on_the_ledger_before_they_are_marked_as_seen(
    site: _Site, server: _ImapServer, imap: ImapResource, cache: CacheResource
) -> None:
    # Given  an unread email, and a look at the ledger as it is marked as seen
    server.add("<a@example.com>", site.eml.read_bytes())
    ledger_when_marked: list[dict[str, str | None]] = []
    server.on_mark_seen = lambda uids: ledger_when_marked.append(
        _tracked(cache, site.name)
    )

    # When   the sensor ticks
    _tick(site, imap, cache)

    # Then   it was already there, tied to the parser deployed for this site
    assert ledger_when_marked == [
        {"<a@example.com>": source_fingerprint(*site.parser_modules)}
    ]


def test_emails_stay_unread_when_the_ledger_cannot_be_written(
    site: _Site, server: _ImapServer, imap: ImapResource, cache: CacheResource
) -> None:
    # Given  an unread email and a ledger that fails
    server.add("<a@example.com>", site.eml.read_bytes())

    # When   the sensor ticks
    with (
        patch(
            "flathunt.defs.guards.ParseGuardStore.mark_queued",
            side_effect=OSError("disk full"),
        ),
        pytest.raises(OSError, match="disk full"),
    ):
        _tick(site, imap, cache)

    # Then   the email is still unread, so the next tick finds it again
    assert server.seen == set()


# ---------------------------------------------------------------------------
# Asset
# ---------------------------------------------------------------------------


def test_asset_without_message_ids_leaves_the_mailbox_alone(
    site: _Site, server: _ImapServer, imap: ImapResource, cache: CacheResource
) -> None:
    result = _materialize(site, imap, cache, [])

    assert result.output_for_node(site.asset_name) == []
    assert _metadata(result) == {"alert_count": 0, "property_count": 0}
    assert server.connections == []


def test_asset_parses_every_email_and_reports_the_totals(
    site: _Site, server: _ImapServer, imap: ImapResource, cache: CacheResource
) -> None:
    # Given  two readable emails, one the parser chokes on and one since deleted
    ids = ["<a@example.com>", "<b@example.com>"]
    for message_id in ids:
        server.add(message_id, site.eml.read_bytes())
    server.add(
        "<bad@example.com>",
        b"Subject: Plain\r\nDate: Thu, 01 Jan 2026 00:00:00 +0000\r\n\r\nno HTML",
    )

    # When   the asset runs
    result = _materialize(
        site, imap, cache, [*ids, "<bad@example.com>", "<gone@example.com>"]
    )

    # Then   the readable ones are parsed, in the order they were queued
    alerts = result.output_for_node(site.asset_name)
    assert [a.message_id for a in alerts] == [*ids, "<bad@example.com>"]
    per_email = len(alerts[0].properties)
    assert per_email > 0
    assert _metadata(result) == {
        "alert_count": 3,
        "property_count": 2 * per_email,
        "missing_property_count": 1,
    }

    # and the unreadable one is stood in for and kept for the next parser
    stand_in = alerts[2].model_dump()
    assert "No HTML part" in stand_in.pop("parse_error")
    assert stand_in == {
        "message_id": "<bad@example.com>",
        "subject": "Plain",
        "received_at": datetime(2026, 1, 1, tzinfo=UTC),
        "properties": [],
        "declared_count": None,
        **site.stand_in_extras,
    }
    assert _tracked(cache, site.name) == {
        "<bad@example.com>": source_fingerprint(*site.parser_modules)
    }


def test_mailbox_failure_fails_the_run_and_keeps_the_emails(
    site: _Site, server: _ImapServer, imap: ImapResource, cache: CacheResource
) -> None:
    # Given  a queued email, and a mailbox that then stops answering
    server.add("<a@example.com>", site.eml.read_bytes())
    _tick(site, imap, cache)
    server.fetch_status = "NO"

    # When   the asset runs
    result = _materialize(site, imap, cache, ["<a@example.com>"])

    # Then   that is not mistaken for an email deleted from the mailbox
    assert not result.success
    assert list(_tracked(cache, site.name)) == ["<a@example.com>"]


def test_layout_change_is_logged_with_what_was_missed(
    site: _Site,
    server: _ImapServer,
    imap: ImapResource,
    cache: CacheResource,
    capfd: pytest.CaptureFixture[str],
) -> None:
    # Given  an email that promises listings in a layout nobody knows
    server.add(
        "<a@example.com>",
        b"Subject: we've found you 15 properties in London\r\n"
        b"Date: Thu, 01 Jan 2026 00:00:00 +0000\r\n"
        b"Content-Type: text/html\r\n\r\n"
        b"<p>15 new properties to buy</p>"
        b'<a href="https://www.rightmove.co.uk/properties/123456789">x</a>'
        b'<a href="https://www.zoopla.co.uk/for-sale/details/12345678/">x</a>',
    )

    # When   the asset runs
    result = _materialize(site, imap, cache, ["<a@example.com>"])

    # Then   the run log names the email and says the layout has changed
    (alert,) = result.output_for_node(site.asset_name)
    assert alert.parse_error is None
    assert alert.missing_count > 0
    (warning,) = [
        line for line in capfd.readouterr().err.splitlines() if "layout has" in line
    ]
    assert "WARNING" in warning
    assert "we've found you 15 properties in London" in warning
    assert "15 listing(s) and links 1" in warning
    assert f"only {len(alert.properties)} parsed" in warning
