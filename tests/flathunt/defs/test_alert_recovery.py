"""Alert emails a parser cannot read are kept, reported and retried.

Each test runs for both sites. The mailbox is a fake: nothing here talks to
IMAP or SMTP.
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

import dagster as dg
import pytest

import flathunt.defs.rightmove_email.alerts as rightmove_alerts
import flathunt.defs.zoopla.alerts as zoopla_alerts
from flathunt.defs.guards import open_guard_store
from flathunt.defs.resources import CacheResource, ImapResource, SmtpResource
from rightmove.imap import RightmoveRawEmail
from zoopla.imap import ZooplaRawEmail

_TESTS = Path(__file__).parent.parent.parent
_ZOOPLA_EML = _TESTS / "zoopla" / "fixtures" / "price_reduced_7_properties.eml"
_RIGHTMOVE_EML = next((_TESTS / "rightmove" / "fixtures").glob("*.eml"))


@dataclass(frozen=True)
class _Site:
    name: str
    module: Any
    sensor: Any
    asset: Any
    checks: tuple[Any, ...]
    config_cls: Any
    raw_email_cls: Any
    checker_name: str
    parser_name: str
    eml: Path

    @property
    def asset_name(self) -> str:
        return f"{self.name}_property_alerts"


_SITES = [
    _Site(
        name="zoopla",
        module=zoopla_alerts,
        sensor=zoopla_alerts.zoopla_email_sensor,
        asset=zoopla_alerts.zoopla_property_alerts,
        checks=(
            zoopla_alerts.zoopla_alerts_fully_parsed,
            zoopla_alerts.zoopla_alerts_yield_listings,
        ),
        config_cls=zoopla_alerts.ZooplaAlertsConfig,
        raw_email_cls=ZooplaRawEmail,
        checker_name="ZooplaImapChecker",
        parser_name="parse_zoopla_alert_email",
        eml=_ZOOPLA_EML,
    ),
    _Site(
        name="rightmove",
        module=rightmove_alerts,
        sensor=rightmove_alerts.rightmove_email_sensor,
        asset=rightmove_alerts.rightmove_property_alerts,
        checks=(
            rightmove_alerts.rightmove_alerts_fully_parsed,
            rightmove_alerts.rightmove_alerts_yield_listings,
        ),
        config_cls=rightmove_alerts.RightmoveAlertsConfig,
        raw_email_cls=RightmoveRawEmail,
        checker_name="RightmoveImapChecker",
        parser_name="parse_rightmove_alert_email",
        eml=_RIGHTMOVE_EML,
    ),
]


class _Mailbox:
    """A fake IMAP checker holding alert emails and their unread flags."""

    def __init__(self, site: _Site, message_ids: list[str]) -> None:
        self.emails = {
            message_id: site.raw_email_cls(
                uid=str(100 + i),
                message_id=message_id,
                subject=f"Alert {i}",
                received_at=datetime(2026, 1, 1, tzinfo=UTC),
                raw_bytes=site.eml.read_bytes(),
            )
            for i, message_id in enumerate(message_ids)
        }
        self.unseen_uids = {e.uid for e in self.emails.values()}

    def __enter__(self) -> "_Mailbox":
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def fetch_unseen_alerts(self) -> list[Any]:
        return [e for e in self.emails.values() if e.uid in self.unseen_uids]

    def fetch_by_message_id(self, message_id: str) -> Any:
        return self.emails[message_id]

    def mark_seen(self, uids: list[str]) -> None:
        self.unseen_uids -= set(uids)


@dataclass
class _Harness:
    site: _Site
    mailbox: _Mailbox
    cache: CacheResource
    imap: ImapResource
    cursor: str | None = None

    def tick(self) -> list[dg.RunRequest]:
        ctx = dg.build_sensor_context(
            cursor=self.cursor, resources={"imap": self.imap, "cache": self.cache}
        )
        result = self.site.sensor(ctx, imap=self.imap, cache=self.cache)
        self.cursor = result.cursor
        return list(result.run_requests or [])

    def run(self, message_ids: list[str]) -> list[Any]:
        return self.site.asset(
            dg.build_asset_context(),
            config=self.site.config_cls(message_ids=message_ids),
            imap=self.imap,
            cache=self.cache,
        )

    def run_requested(self, request: dg.RunRequest) -> list[Any]:
        return self.run(self.requested_ids(request))

    def requested_ids(self, request: dg.RunRequest) -> list[str]:
        return request.run_config["ops"][self.site.asset_name]["config"]["message_ids"]

    def tracked_ids(self) -> list[str]:
        with open_guard_store(self.cache) as store:
            return [e.message_id for e in store.tracked(self.site.name)]


@pytest.fixture(params=_SITES, ids=lambda site: site.name)
def site(request: pytest.FixtureRequest) -> _Site:
    return request.param


@pytest.fixture
def make_harness(
    site: _Site, tmp_path: Path
) -> Iterator[Callable[[list[str]], _Harness]]:
    patches: list[Any] = []

    def _make(message_ids: list[str]) -> _Harness:
        mailbox = _Mailbox(site, message_ids)
        patcher = patch.object(site.module, site.checker_name, return_value=mailbox)
        patcher.start()
        patches.append(patcher)
        return _Harness(
            site=site,
            mailbox=mailbox,
            cache=CacheResource(data_dir=str(tmp_path)),
            imap=ImapResource(
                host="imap.example.com", username="user", password="pass"
            ),
        )

    yield _make
    for patcher in patches:
        patcher.stop()


def _layout_changed(site: _Site) -> Any:
    """Make the site's parser behave as it does when the email layout changes."""
    real_parser = getattr(site.module, site.parser_name)

    def _parse(raw_bytes: bytes) -> Any:
        return real_parser(raw_bytes).model_copy(update={"properties": []})

    return patch.object(site.module, site.parser_name, side_effect=_parse)


def test_fully_parsed_email_leaves_nothing_behind(
    make_harness: Callable[[list[str]], _Harness],
) -> None:
    # Given  one unread alert email
    harness = make_harness(["<a@example.com>"])

    # When   the sensor queues it and the run parses it in full
    (request,) = harness.tick()
    (alert,) = harness.run_requested(request)

    # Then   the email is read, nothing is kept, and later ticks do nothing
    assert alert.missing_count == 0
    assert alert.properties
    assert harness.mailbox.unseen_uids == set()
    assert harness.tracked_ids() == []
    assert harness.tick() == []


def test_incompletely_parsed_email_is_kept_without_looping(
    make_harness: Callable[[list[str]], _Harness], site: _Site
) -> None:
    # Given  an alert email whose layout the parser no longer understands
    harness = make_harness(["<a@example.com>"])
    (request,) = harness.tick()

    # When   the run parses it
    with _layout_changed(site):
        (alert,) = harness.run_requested(request)

    # Then   the email is kept
    assert alert.missing_count > 0
    assert harness.tracked_ids() == ["<a@example.com>"]

    # and the sensor does not queue it again while the parser is unchanged
    assert [harness.tick() for _ in range(50)] == [[]] * 50


def test_kept_email_is_recovered_once_the_parser_is_fixed(
    make_harness: Callable[[list[str]], _Harness],
    site: _Site,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given  an email kept because the parser could not read it
    harness = make_harness(["<a@example.com>"])
    (first,) = harness.tick()
    with _layout_changed(site):
        harness.run_requested(first)

    # When   a fixed parser is deployed and the sensor ticks
    monkeypatch.setattr(site.module, "_PARSER_FINGERPRINT", "fixed-parser")
    (retry,) = harness.tick()

    # Then   the email is queued again under a run key Dagster has not seen
    assert harness.requested_ids(retry) == ["<a@example.com>"]
    assert retry.run_key != first.run_key
    assert retry.tags[f"{site.name}/retried_count"] == "1"

    # and once the run reads it in full it is forgotten for good
    (alert,) = harness.run_requested(retry)
    assert alert.missing_count == 0
    assert harness.tracked_ids() == []
    assert harness.tick() == []


def test_unreadable_email_does_not_cost_the_rest_of_the_batch(
    make_harness: Callable[[list[str]], _Harness], site: _Site
) -> None:
    # Given  two queued emails, the first of which the parser chokes on
    harness = make_harness(["<bad@example.com>", "<good@example.com>"])
    (request,) = harness.tick()
    real_parser = getattr(site.module, site.parser_name)
    calls = iter([ValueError("No HTML part found in email")])

    def _parse(raw_bytes: bytes) -> Any:
        for error in calls:
            raise error
        return real_parser(raw_bytes)

    # When   the run parses them
    with patch.object(site.module, site.parser_name, side_effect=_parse):
        bad, good = harness.run_requested(request)

    # Then   the good one is parsed and the bad one is reported and kept
    assert good.properties
    assert good.missing_count == 0
    assert bad.message_id == "<bad@example.com>"
    assert bad.subject == "Alert 0"
    assert bad.properties == []
    assert bad.parse_error == "ValueError: No HTML part found in email"
    assert bad.missing_count == 1
    assert harness.tracked_ids() == ["<bad@example.com>"]


def test_email_deleted_from_the_mailbox_is_reported_then_dropped(
    make_harness: Callable[[list[str]], _Harness],
) -> None:
    # Given  a queued email that has since been deleted from the mailbox
    harness = make_harness(["<a@example.com>", "<b@example.com>"])
    (request,) = harness.tick()
    del harness.mailbox.emails["<a@example.com>"]

    # When   the run fetches the batch
    gone, kept = harness.run_requested(request)

    # Then   the run carries on, the loss is visible to the check
    assert gone.parse_error == "email is no longer in the mailbox"
    assert gone.missing_count == 1
    assert kept.missing_count == 0
    # and nothing is retried: there is no email left to read
    assert harness.tracked_ids() == []


def test_alert_keeps_the_message_id_the_sensor_queued(
    make_harness: Callable[[list[str]], _Harness],
) -> None:
    # Given  an email queued under an ID that differs from its own header
    #        (the fixture's Message-ID is not the one the mailbox reports)
    harness = make_harness(["<queued-id@example.com>"])
    (request,) = harness.tick()

    # When   the run parses it
    (alert,) = harness.run_requested(request)

    # Then   the alert carries the queued ID, so the ledger can settle it
    assert alert.message_id == "<queued-id@example.com>"
    assert harness.tracked_ids() == []


def test_failed_check_emails_the_owner_when_the_job_runs(
    make_harness: Callable[[list[str]], _Harness], site: _Site
) -> None:
    # Given  a queued email whose layout the parser no longer understands
    harness = make_harness(["<a@example.com>"])
    (request,) = harness.tick()
    smtp = SmtpResource(
        host="smtp.example.com",
        username="user",
        password="pass",
        from_address="flathunt@example.com",
        to_addresses=["owner@example.com"],
    )

    # When   the alerts asset and its checks execute as a real Dagster run
    with (
        _layout_changed(site),
        patch("flathunt.defs.guards.send_email") as send,
        dg.DagsterInstance.ephemeral() as instance,
    ):
        result = dg.materialize(
            [site.asset, *site.checks],
            instance=instance,
            resources={"imap": harness.imap, "cache": harness.cache, "smtp": smtp},
            run_config=request.run_config,
        )

    # Then   the run succeeds, the completeness check fails
    assert result.success
    outcomes = {e.check_name: e.passed for e in result.get_asset_check_evaluations()}
    assert outcomes == {
        f"{site.name}_alerts_fully_parsed": False,
        f"{site.name}_alerts_yield_listings": True,
    }
    # and the owner is emailed about it
    send.assert_called_once()
    assert f"{site.name}_alerts_fully_parsed" in send.call_args.args[1]
