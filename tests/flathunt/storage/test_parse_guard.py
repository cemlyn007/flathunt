"""The state and rules behind the parsing guards."""

from pathlib import Path

import pytest

import flathunt.storage.parse_guard as parse_guard
from flathunt.storage.parse_guard import (
    MAX_QUEUE_ATTEMPTS,
    NOTIFICATION_INTERVAL,
    STALE_QUEUE_INTERVAL,
    ZERO_YIELD_STREAK,
    IncompleteEmail,
    ParseGuardStore,
    evaluate_fill,
    source_fingerprint,
)

_NOW = 1_800_000_000.0


@pytest.fixture
def store(tmp_path: Path) -> ParseGuardStore:
    return ParseGuardStore(tmp_path / "guard.db")


def _incomplete(message_id: str) -> IncompleteEmail:
    return IncompleteEmail(message_id, f"subject {message_id}", "2 listing(s) lost")


class TestAlertEmailLedger:
    def test_fully_parsed_email_is_forgotten(self, store: ParseGuardStore) -> None:
        # Given  an email handed to a run
        store.mark_queued("zoopla", ["<a>"], "v1", _NOW)

        # When   the run reports it fully parsed
        store.settle(
            "zoopla", resolved_ids=["<a>"], incomplete=[], fingerprint="v1", now=_NOW
        )

        # Then   nothing is kept
        assert store.tracked("zoopla") == []

    def test_incomplete_email_is_kept_with_its_reason(
        self, store: ParseGuardStore
    ) -> None:
        # Given  an email handed to a run
        store.mark_queued("zoopla", ["<a>"], "v1", _NOW)

        # When   the run reports it incompletely parsed
        store.settle(
            "zoopla",
            resolved_ids=[],
            incomplete=[_incomplete("<a>")],
            fingerprint="v1",
            now=_NOW + 5,
        )

        # Then   it is kept against the parser that failed on it
        (kept,) = store.tracked("zoopla")
        assert kept.message_id == "<a>"
        assert kept.subject == "subject <a>"
        assert kept.reason == "2 listing(s) lost"
        assert kept.parser_fingerprint == "v1"
        assert kept.queued_at is None

    def test_incomplete_email_is_not_retried_by_the_same_parser(
        self, store: ParseGuardStore
    ) -> None:
        # Given  an email the current parser could not read in full
        store.settle(
            "zoopla",
            resolved_ids=[],
            incomplete=[_incomplete("<a>")],
            fingerprint="v1",
            now=_NOW,
        )

        # When   asked what is due, however much later
        due = store.due_for_retry("zoopla", "v1", _NOW + 365 * 24 * 3600)

        # Then   nothing is: retrying a broken parser would only loop
        assert due == []

    def test_incomplete_email_is_due_once_the_parser_changes(
        self, store: ParseGuardStore
    ) -> None:
        # Given  an email an older parser could not read in full
        store.settle(
            "zoopla",
            resolved_ids=[],
            incomplete=[_incomplete("<a>")],
            fingerprint="v1",
            now=_NOW,
        )

        # When   asked what is due under a changed parser
        due = store.due_for_retry("zoopla", "v2", _NOW + 60)

        # Then   the email is due
        assert [e.message_id for e in due] == ["<a>"]

    def test_requeued_email_is_not_due_again_while_its_run_is_pending(
        self, store: ParseGuardStore
    ) -> None:
        # Given  a kept email queued again under a changed parser
        store.settle(
            "zoopla",
            resolved_ids=[],
            incomplete=[_incomplete("<a>")],
            fingerprint="v1",
            now=_NOW,
        )
        store.mark_queued("zoopla", ["<a>"], "v1", _NOW + 60)

        # When   asked what is due before its run has reported back
        due = store.due_for_retry("zoopla", "v2", _NOW + 3600)

        # Then   it is not queued a second time
        assert due == []

    def test_email_whose_run_never_reported_back_is_due_after_a_day(
        self, store: ParseGuardStore
    ) -> None:
        # Given  an email handed to a run that then died
        store.mark_queued("zoopla", ["<a>"], "v1", _NOW)

        # When / Then  it becomes due only once the run is long overdue
        assert store.due_for_retry("zoopla", "v1", _NOW + 3600) == []
        due = store.due_for_retry("zoopla", "v1", _NOW + STALE_QUEUE_INTERVAL)
        assert [e.message_id for e in due] == ["<a>"]

    def test_email_is_abandoned_after_too_many_dead_runs(
        self, store: ParseGuardStore
    ) -> None:
        # Given  an email handed to a run as often as is allowed
        now = _NOW
        for _ in range(MAX_QUEUE_ATTEMPTS):
            store.mark_queued("zoopla", ["<a>"], "v1", now)
            now += STALE_QUEUE_INTERVAL

        # When   asked what is due
        # Then   it is no longer retried, but is still on record
        assert store.due_for_retry("zoopla", "v1", now) == []
        assert [e.attempts for e in store.tracked("zoopla")] == [MAX_QUEUE_ATTEMPTS]

    def test_abandoned_email_is_due_again_once_the_parser_changes(
        self, store: ParseGuardStore
    ) -> None:
        # Given  an email whose runs all died under parser v1
        now = _NOW
        for _ in range(MAX_QUEUE_ATTEMPTS):
            store.mark_queued("zoopla", ["<a>"], "v1", now)
            now += STALE_QUEUE_INTERVAL

        # When   a changed parser is deployed
        due = store.due_for_retry("zoopla", "v2", now)

        # Then   it is queued once more, and not again under that same parser
        assert [e.message_id for e in due] == ["<a>"]
        store.mark_queued("zoopla", ["<a>"], "v2", now)
        assert (
            store.due_for_retry("zoopla", "v2", now + 10 * STALE_QUEUE_INTERVAL) == []
        )

    def test_sources_are_kept_apart(self, store: ParseGuardStore) -> None:
        # Given  the same message id queued for both sites
        store.mark_queued("zoopla", ["<a>"], "v1", _NOW)
        store.mark_queued("rightmove", ["<a>"], "v1", _NOW)

        # When   one site's run resolves it
        store.settle(
            "zoopla", resolved_ids=["<a>"], incomplete=[], fingerprint="v1", now=_NOW
        )

        # Then   the other site's record is untouched
        assert store.tracked("zoopla") == []
        assert len(store.tracked("rightmove")) == 1

    def test_state_survives_reopening(self, tmp_path: Path) -> None:
        # Given  an incomplete email recorded by one process
        with ParseGuardStore(tmp_path / "guard.db") as first:
            first.settle(
                "zoopla",
                resolved_ids=[],
                incomplete=[_incomplete("<a>")],
                fingerprint="v1",
                now=_NOW,
            )

        # When   another process opens the same file
        with ParseGuardStore(tmp_path / "guard.db") as second:
            # Then   the email is still there
            assert [e.message_id for e in second.tracked("zoopla")] == ["<a>"]


class TestYields:
    def test_recent_yields_are_newest_first(self, store: ParseGuardStore) -> None:
        store.record_yields("zoopla", [("<a>", 3)], _NOW)
        store.record_yields("zoopla", [("<b>", 0)], _NOW + 1)

        assert store.recent_yields("zoopla", 10) == [0, 3]

    def test_reprocessing_an_email_replaces_its_count(
        self, store: ParseGuardStore
    ) -> None:
        # Given  an email that first produced nothing
        store.record_yields("zoopla", [("<a>", 0)], _NOW)

        # When   it is processed again and now produces listings
        store.record_yields("zoopla", [("<a>", 4)], _NOW + 1)

        # Then   only the latest outcome counts
        assert store.recent_yields("zoopla", 10) == [4]

    def test_history_is_bounded(self, store: ParseGuardStore) -> None:
        for i in range(120):
            store.record_yields("zoopla", [(f"<{i}>", 1)], _NOW + i)

        assert len(store.recent_yields("zoopla", 1000)) < 120
        assert len(store.recent_yields("zoopla", ZERO_YIELD_STREAK)) == (
            ZERO_YIELD_STREAK
        )


class TestNotificationThrottle:
    def test_first_notification_is_due(self, store: ParseGuardStore) -> None:
        assert store.notification_due("check", _NOW)

    def test_second_notification_waits_a_day(self, store: ParseGuardStore) -> None:
        store.record_notification("check", _NOW)

        assert not store.notification_due("check", _NOW + NOTIFICATION_INTERVAL - 1)
        assert store.notification_due("check", _NOW + NOTIFICATION_INTERVAL)

    def test_checks_are_throttled_separately(self, store: ParseGuardStore) -> None:
        store.record_notification("check", _NOW)

        assert store.notification_due("other_check", _NOW + 1)


class TestSourceFingerprint:
    def test_is_stable_for_unchanged_code(self) -> None:
        assert source_fingerprint(parse_guard) == source_fingerprint(parse_guard)

    def test_changes_when_the_code_changes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Given  a module whose source file is then edited
        source = tmp_path / "fake_parser.py"
        source.write_text("VERSION = 1\n")
        monkeypatch.setattr(parse_guard, "__file__", str(source))
        before = source_fingerprint(parse_guard)

        # When   its code changes
        source.write_text("VERSION = 2\n")

        # Then   so does the fingerprint
        assert source_fingerprint(parse_guard) != before

    def test_module_without_source_is_rejected(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(parse_guard, "__file__", None)

        with pytest.raises(ValueError, match="no source file"):
            source_fingerprint(parse_guard)


class TestEvaluateFill:
    def test_fully_filled_batch_passes(self) -> None:
        report = evaluate_fill(attempted=20, failed=0, missing={"address": 0})

        assert report.passed
        assert report.parsed == 20

    def test_empty_batch_passes(self) -> None:
        assert evaluate_fill(attempted=0, failed=0, missing={"address": 0}).passed

    @pytest.mark.parametrize("size", [1, 2])
    def test_tiny_batch_never_fails(self, size: int) -> None:
        # Given  a batch of one or two where everything went wrong
        # When / Then  it is too small to judge
        assert evaluate_fill(attempted=size, failed=size, missing={}).passed
        assert evaluate_fill(attempted=size, failed=0, missing={"address": size}).passed

    def test_a_few_bad_listings_in_a_large_batch_pass(self) -> None:
        report = evaluate_fill(attempted=40, failed=4, missing={"address": 5})

        assert report.passed

    def test_three_failures_in_a_small_batch_fail(self) -> None:
        report = evaluate_fill(attempted=3, failed=3, missing={})

        assert not report.passed
        assert report.problems == ["3 of 3 detail pages could not be fetched or parsed"]

    def test_field_missing_from_many_parsed_listings_fails(self) -> None:
        report = evaluate_fill(
            attempted=12, failed=2, missing={"address": 0, "coordinates": 6}
        )

        assert report.problems == ["6 of 10 parsed listings have no coordinates"]

    def test_field_threshold_can_be_relaxed(self) -> None:
        # Given  4 of 10 listings without a bedroom count
        missing = {"bedrooms": 4}

        # When / Then  it fails by default but not with a looser limit
        assert not evaluate_fill(attempted=10, failed=0, missing=missing).passed
        assert evaluate_fill(
            attempted=10, failed=0, missing=missing, max_missing_share={"bedrooms": 0.5}
        ).passed
