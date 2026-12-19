"""Batch planning, settling and owner notification for the parsing guards."""

import itertools
import logging
from dataclasses import dataclass, field
from pathlib import Path
from unittest.mock import MagicMock, patch

import dagster as dg
import pytest

from flathunt.defs.guards import (
    alerts_fully_parsed_result,
    alerts_yield_listings_result,
    hold_back_unread,
    open_guard_store,
    plan_alert_batch,
    settle_alerts,
)
from flathunt.defs.resources import CacheResource, SmtpResource
from flathunt.listings.model import Listing
from flathunt.storage.parse_guard import (
    RETRY_BATCH_INTERVAL,
    RETRY_BATCH_SIZE,
    ZERO_YIELD_STREAK,
)

_NOW = 1_800_000_000.0


@dataclass
class _Alert:
    message_id: str
    subject: str = "New listings: 3 new properties for sale"
    properties: list[object] = field(default_factory=lambda: [object()])
    missing_count: int = 0
    parse_error: str | None = None


class _Context:
    """The guards only log through their context, so a logger is enough."""

    log = logging.getLogger("tests.guards")


@dataclass
class _Card:
    listing_id: str


@dataclass
class _CardAlert:
    message_id: str
    properties: list[_Card]


def _broken(message_id: str) -> _Alert:
    return _Alert(message_id, properties=[], missing_count=3)


@pytest.fixture
def cache(tmp_path: Path) -> CacheResource:
    return CacheResource(data_dir=str(tmp_path))


def _smtp(to_addresses: list[str] | None = None) -> SmtpResource:
    return SmtpResource(
        host="smtp.example.com",
        username="user",
        password="pass",
        from_address="flathunt@example.com",
        to_addresses=["owner@example.com"] if to_addresses is None else to_addresses,
    )


def _plan(
    cache: CacheResource,
    unseen: list[str],
    *,
    fingerprint: str = "v1",
    cursor: str | None = None,
    now: float = _NOW,
):
    return plan_alert_batch(
        cache=cache,
        source="zoopla",
        fingerprint=fingerprint,
        unseen_message_ids=unseen,
        cursor=cursor,
        now=now,
    )


def _settle(
    cache: CacheResource,
    alerts: list[_Alert],
    *,
    fingerprint: str = "v1",
    unavailable_ids: tuple[str, ...] = (),
    now: float = _NOW,
) -> None:
    settle_alerts(
        _Context(),
        cache=cache,
        source="zoopla",
        fingerprint=fingerprint,
        alerts=alerts,
        unavailable_ids=unavailable_ids,
        now=now,
    )


class TestPlanAlertBatch:
    def test_nothing_to_do_yields_no_batch(self, cache: CacheResource) -> None:
        assert _plan(cache, []) is None

    def test_unread_emails_are_batched(self, cache: CacheResource) -> None:
        batch = _plan(cache, ["<a>", "<b>"])

        assert batch is not None
        assert batch.message_ids == ["<a>", "<b>"]
        assert batch.retried_count == 0
        assert batch.cursor is None

    def test_run_key_depends_only_on_the_set_of_unread_emails(
        self, cache: CacheResource
    ) -> None:
        first = _plan(cache, ["<a>", "<b>"])
        second = _plan(cache, ["<b>", "<a>"], now=_NOW + 300)

        assert first is not None
        assert second is not None
        assert first.run_key == second.run_key

    def test_incomplete_email_is_not_batched_again_by_the_same_parser(
        self, cache: CacheResource
    ) -> None:
        # Given  an email the current parser could not read in full
        _plan(cache, ["<a>"])
        _settle(cache, [_broken("<a>")])

        # When   the sensor ticks again and again with no new mail
        ticks = [_plan(cache, [], now=_NOW + 300 * i) for i in range(1, 600)]

        # Then   no run is ever requested for it
        assert ticks == [None] * len(ticks)

    def test_incomplete_email_is_batched_again_when_the_parser_changes(
        self, cache: CacheResource
    ) -> None:
        # Given  an email an older parser could not read in full
        first = _plan(cache, ["<a>"])
        _settle(cache, [_broken("<a>")])

        # When   the sensor ticks under a changed parser
        retry = _plan(cache, [], fingerprint="v2", now=_NOW + 300)

        # Then   the email is queued again, under a run key Dagster has not seen
        assert first is not None
        assert retry is not None
        assert retry.message_ids == ["<a>"]
        assert retry.retried_count == 1
        assert retry.run_key != first.run_key
        assert retry.cursor == str(_NOW + 300)

    def test_retried_email_is_queued_only_once_per_parser_change(
        self, cache: CacheResource
    ) -> None:
        # Given  a kept email queued again under a changed parser
        _plan(cache, ["<a>"])
        _settle(cache, [_broken("<a>")])
        retry = _plan(cache, [], fingerprint="v2", now=_NOW + 300)
        assert retry is not None

        # When   the changed parser cannot read it either
        _settle(cache, [_broken("<a>")], fingerprint="v2", now=_NOW + 400)

        # Then   later ticks leave it alone
        later = _plan(
            cache,
            [],
            fingerprint="v2",
            cursor=retry.cursor,
            now=_NOW + 10 * RETRY_BATCH_INTERVAL,
        )
        assert later is None

    def test_recovered_email_is_forgotten(self, cache: CacheResource) -> None:
        # Given  a kept email that a changed parser now reads in full
        _plan(cache, ["<a>"])
        _settle(cache, [_broken("<a>")])
        _plan(cache, [], fingerprint="v2", now=_NOW + 300)
        _settle(cache, [_Alert("<a>")], fingerprint="v2", now=_NOW + 400)

        # When / Then  nothing is tracked or retried any more
        with open_guard_store(cache) as store:
            assert store.tracked("zoopla") == []
        assert _plan(cache, [], fingerprint="v3", now=_NOW + 10_000) is None

    def test_backlog_is_released_in_limited_batches(self, cache: CacheResource) -> None:
        # Given  a backlog of kept emails larger than one batch
        backlog = [f"<{i:03d}>" for i in range(RETRY_BATCH_SIZE * 2 + 5)]
        _plan(cache, backlog)
        _settle(cache, [_broken(m) for m in backlog])

        # When   the sensor ticks every five minutes under a changed parser
        released: list[tuple[float, int]] = []
        cursor: str | None = None
        for i in range(1, 25):
            now = _NOW + 300 * i
            batch = _plan(cache, [], fingerprint="v2", cursor=cursor, now=now)
            if batch is not None:
                cursor = batch.cursor
                released.append((now, len(batch.message_ids)))

        # Then   each batch is capped and batches are spaced apart
        assert [size for _, size in released] == [
            RETRY_BATCH_SIZE,
            RETRY_BATCH_SIZE,
            5,
        ]
        times = [at for at, _ in released]
        assert all(b - a >= RETRY_BATCH_INTERVAL for a, b in itertools.pairwise(times))

    def test_new_mail_is_not_held_back_by_the_retry_interval(
        self, cache: CacheResource
    ) -> None:
        # Given  a retry batch was released a moment ago
        _plan(cache, ["<a>"])
        _settle(cache, [_broken("<a>")])

        # When   new mail arrives before the next retry batch is allowed
        batch = _plan(
            cache, ["<new>"], fingerprint="v2", cursor=str(_NOW), now=_NOW + 300
        )

        # Then   the new mail is queued alone
        assert batch is not None
        assert batch.message_ids == ["<new>"]
        assert batch.retried_count == 0

    def test_unread_kept_email_is_not_listed_twice(self, cache: CacheResource) -> None:
        # Given  a kept email that someone marked unread again
        _plan(cache, ["<a>"])
        _settle(cache, [_broken("<a>")])

        # When   the sensor ticks under a changed parser
        batch = _plan(cache, ["<a>"], fingerprint="v2", now=_NOW + 300)

        # Then   it appears once
        assert batch is not None
        assert batch.message_ids == ["<a>"]


class TestSettleAlerts:
    def test_email_gone_from_the_mailbox_is_forgotten(
        self, cache: CacheResource
    ) -> None:
        # Given  a queued email that can no longer be fetched
        _plan(cache, ["<a>"])
        gone = _Alert("<a>", properties=[], missing_count=1, parse_error="gone")

        # When   the run settles
        _settle(cache, [gone], unavailable_ids=("<a>",))

        # Then   it is not kept for retry and does not count as a barren email
        with open_guard_store(cache) as store:
            assert store.tracked("zoopla") == []
            assert store.recent_yields("zoopla", 10) == []

    def test_unreadable_email_is_kept_with_its_error(
        self, cache: CacheResource
    ) -> None:
        unreadable = _Alert(
            "<a>", properties=[], missing_count=1, parse_error="ValueError: no HTML"
        )

        _settle(cache, [unreadable])

        with open_guard_store(cache) as store:
            (kept,) = store.tracked("zoopla")
        assert kept.reason == "ValueError: no HTML"

    def test_listing_counts_are_recorded(self, cache: CacheResource) -> None:
        _settle(cache, [_Alert("<a>"), _broken("<b>")])

        with open_guard_store(cache) as store:
            assert sorted(store.recent_yields("zoopla", 10)) == [0, 1]


def _fully_parsed(
    cache: CacheResource, smtp: SmtpResource, alerts: list[_Alert]
) -> dg.AssetCheckResult:
    return alerts_fully_parsed_result(
        _Context(),
        cache=cache,
        smtp=smtp,
        check_name="zoopla_alerts_fully_parsed",
        alerts=alerts,
    )


class TestOwnerNotification:
    def test_passing_check_sends_nothing(self, cache: CacheResource) -> None:
        with patch("flathunt.defs.guards.send_email") as send:
            result = _fully_parsed(cache, _smtp(), [_Alert("<a>")])

        assert result.passed
        send.assert_not_called()

    def test_failing_check_emails_the_owner(self, cache: CacheResource) -> None:
        # Given  an alert that lost its listings
        broken = _Alert("<a>", subject="5 new <b>flats</b>", missing_count=5)

        # When   the check runs
        with patch("flathunt.defs.guards.send_email") as send:
            result = _fully_parsed(cache, _smtp(), [_Alert("<ok>"), broken])

        # Then   it fails and the owner is told which check and which email
        assert not result.passed
        send.assert_called_once()
        _, subject, body = send.call_args.args
        assert "zoopla_alerts_fully_parsed" in subject
        assert "1 of 2 alert email(s) were not fully parsed" in body
        assert "missing 5" in body
        # and the email's own subject cannot inject markup
        assert "<b>flats</b>" not in body

    def test_owner_is_told_at_most_once_a_day(self, cache: CacheResource) -> None:
        with (
            patch("flathunt.defs.guards.send_email") as send,
            patch("flathunt.defs.guards.time.time") as clock,
        ):
            clock.return_value = _NOW
            _fully_parsed(cache, _smtp(), [_broken("<a>")])
            clock.return_value = _NOW + 3600
            _fully_parsed(cache, _smtp(), [_broken("<b>")])
            assert send.call_count == 1

            clock.return_value = _NOW + 25 * 3600
            _fully_parsed(cache, _smtp(), [_broken("<c>")])
            assert send.call_count == 2

    def test_checks_are_reported_independently(self, cache: CacheResource) -> None:
        with patch("flathunt.defs.guards.send_email") as send:
            _fully_parsed(cache, _smtp(), [_broken("<a>")])
            alerts_fully_parsed_result(
                _Context(),
                cache=cache,
                smtp=_smtp(),
                check_name="rightmove_alerts_fully_parsed",
                alerts=[_broken("<b>")],
            )

        assert send.call_count == 2

    def test_failed_send_does_not_fail_the_check_and_is_retried(
        self, cache: CacheResource
    ) -> None:
        # Given  the mail server is down
        with patch(
            "flathunt.defs.guards.send_email", side_effect=OSError("connection refused")
        ):
            # When   a failing check tries to report
            result = _fully_parsed(cache, _smtp(), [_broken("<a>")])

        # Then   the check still returns its failure
        assert not result.passed

        # and the next failing run tries again rather than waiting a day
        with patch("flathunt.defs.guards.send_email") as send:
            _fully_parsed(cache, _smtp(), [_broken("<a>")])
        send.assert_called_once()

    def test_no_recipients_means_no_send(self, cache: CacheResource) -> None:
        with patch("flathunt.defs.guards.send_email") as send:
            result = _fully_parsed(cache, _smtp([]), [_broken("<a>")])

        assert not result.passed
        send.assert_not_called()

    def test_long_list_of_incomplete_emails_is_summarised(
        self, cache: CacheResource
    ) -> None:
        with patch("flathunt.defs.guards.send_email") as send:
            result = _fully_parsed(
                cache, _smtp(), [_broken(f"<{i}>") for i in range(8)]
            )

        body = send.call_args.args[2]
        assert "... and 3 more email(s)" in body
        assert result.metadata["incomplete_alert_count"].value == 8
        assert result.metadata["missing_property_count"].value == 24


class TestYieldCheck:
    def _result(self, cache: CacheResource, send: MagicMock) -> dg.AssetCheckResult:
        return alerts_yield_listings_result(
            _Context(),
            cache=cache,
            smtp=_smtp(),
            check_name="zoopla_alerts_yield_listings",
            source="zoopla",
        )

    def test_passes_with_no_history(self, cache: CacheResource) -> None:
        with patch("flathunt.defs.guards.send_email") as send:
            assert self._result(cache, send).passed

    def test_passes_while_the_barren_run_is_short(self, cache: CacheResource) -> None:
        barren = [_Alert(f"<{i}>", properties=[]) for i in range(ZERO_YIELD_STREAK - 1)]
        _settle(cache, barren)

        with patch("flathunt.defs.guards.send_email") as send:
            assert self._result(cache, send).passed
        send.assert_not_called()

    def test_fails_after_a_long_run_of_barren_emails(
        self, cache: CacheResource
    ) -> None:
        # Given  emails that look complete to the parser yet yield nothing
        barren = [_Alert(f"<{i}>", properties=[]) for i in range(ZERO_YIELD_STREAK)]
        _settle(cache, barren)

        # When   the check runs
        with patch("flathunt.defs.guards.send_email") as send:
            result = self._result(cache, send)

        # Then   it fails and the owner is told
        assert not result.passed
        send.assert_called_once()
        assert "produced no listings" in send.call_args.args[2]

    def test_one_listing_breaks_the_barren_run(self, cache: CacheResource) -> None:
        barren = [_Alert(f"<{i}>", properties=[]) for i in range(ZERO_YIELD_STREAK)]
        _settle(cache, barren)
        _settle(cache, [_Alert("<good>")], now=_NOW + 1)

        with patch("flathunt.defs.guards.send_email") as send:
            assert self._result(cache, send).passed


_HOUR = 3600.0


class TestHoldBackUnread:
    def _hold(
        self,
        cache: CacheResource,
        alerts: dict[str, list[int]],
        unread: set[int],
        now: float,
    ) -> list[int]:
        """Hand over each alert's listings, and return the IDs that go on."""
        ids = dict.fromkeys(i for listing_ids in alerts.values() for i in listing_ids)
        ready = hold_back_unread(
            _Context(),
            cache=cache,
            source="zoopla",
            alerts=[
                _CardAlert(message_id, [_Card(str(i)) for i in listing_ids])
                for message_id, listing_ids in alerts.items()
            ],
            candidates=[
                Listing(
                    id=i, source="zoopla", display_address="", page_read=i not in unread
                )
                for i in ids
            ],
            now=now,
        )
        return [listing.id for listing in ready]

    def test_readable_pages_go_on_at_once(self, cache: CacheResource) -> None:
        assert self._hold(cache, {"a": [1, 2]}, set(), 0.0) == [1, 2]
        assert _plan(cache, [], now=10 * _HOUR) is None

    def test_email_is_queued_every_hour_until_the_page_is_read(
        self, cache: CacheResource
    ) -> None:
        # Given  two emails, one of which has a listing with an unreadable page
        alerts = {"a": [1, 2], "b": [3]}
        assert self._hold(cache, alerts, {2}, 0.0) == [1, 3]

        # Then   only that email is queued again, once, after an hour
        assert _plan(cache, [], now=_HOUR - 1) is None
        batch = _plan(cache, [], now=_HOUR)
        assert batch is not None
        assert batch.message_ids == ["a"]
        assert batch.retried_count == 1
        assert _plan(cache, [], now=1.5 * _HOUR) is None

        # When   the page is read by that run, the listing goes on
        assert self._hold(cache, {"a": [1, 2]}, set(), _HOUR) == [1, 2]
        _settle(cache, [_Alert("a")], now=_HOUR)

        # Then   the email is not queued any more
        assert _plan(cache, [], now=20 * _HOUR) is None

    def test_listing_goes_on_without_its_page_after_three_hours(
        self, cache: CacheResource
    ) -> None:
        for hour in (0, 1, 2):
            assert self._hold(cache, {"a": [1]}, {1}, hour * _HOUR) == []
        assert self._hold(cache, {"a": [1]}, {1}, 3 * _HOUR) == [1]

        # and a later email about it does not make it wait again
        assert self._hold(cache, {"b": [1]}, {1}, 5 * _HOUR) == [1]

    def test_retry_survives_a_run_that_fails(self, cache: CacheResource) -> None:
        """Even if the run had already settled the email itself."""
        assert self._hold(cache, {"a": [1]}, {1}, 0.0) == []

        # Given  retry runs that read the email and then fail
        for hour in (1, 2, 3):
            batch = _plan(cache, [], now=hour * _HOUR)
            assert batch is not None
            assert batch.message_ids == ["a"]
            _settle(cache, [_Alert("a")], now=hour * _HOUR)
            assert _plan(cache, [], now=(hour + 0.9) * _HOUR) is None

        # Then   the email is given up after three of them
        assert _plan(cache, [], now=4 * _HOUR) is None

    def test_a_page_is_tried_again_however_late(self, cache: CacheResource) -> None:
        """The wait may be over by the time the next run gets to it."""
        assert self._hold(cache, {"a": [1]}, {1}, 0.0) == []
        batch = _plan(cache, [], now=8 * _HOUR)
        assert batch is not None
        assert batch.message_ids == ["a"]
        assert self._hold(cache, {"a": [1]}, {1}, 8 * _HOUR) == [1]

    def test_every_email_with_the_listing_is_queued(self, cache: CacheResource) -> None:
        assert self._hold(cache, {"a": [1], "b": [1]}, {1}, 0.0) == []

        batch = _plan(cache, [], now=_HOUR)
        assert batch is not None
        assert batch.message_ids == ["a", "b"]
