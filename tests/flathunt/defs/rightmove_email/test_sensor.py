from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

import dagster as dg
import pytest

from flathunt.defs.resources import CacheResource, ImapResource
from flathunt.defs.rightmove_email import rightmove_email_pipeline
from flathunt.sources.alert_inbox import RawAlertEmail

_FIXTURES = Path(__file__).parents[3] / "rightmove" / "fixtures"


@pytest.fixture
def fake_imap() -> ImapResource:
    return ImapResource(
        host="imap.example.com",
        port=993,
        username="user",
        password="pass",
    )


@pytest.fixture
def fake_cache(tmp_path: Path) -> CacheResource:
    return CacheResource(data_dir=str(tmp_path))


@pytest.fixture
def raw_email() -> RawAlertEmail:
    return RawAlertEmail(
        uid="42",
        message_id="<abc123@mail.rightmove.co.uk>",
        subject="Cemlyn, we've found you 15 properties in London",
        received_at=datetime(2024, 1, 1, tzinfo=UTC),
        raw_bytes=(
            _FIXTURES / "Cemlyn, we've found you 15 properties in London.eml"
        ).read_bytes(),
    )


@pytest.fixture
def mock_checker() -> Callable[[list[RawAlertEmail]], MagicMock]:
    def _make_checker(emails: list[RawAlertEmail]) -> MagicMock:
        checker = MagicMock()
        checker.__enter__ = MagicMock(return_value=checker)
        checker.__exit__ = MagicMock(return_value=False)
        checker.fetch_unseen_alerts.return_value = emails
        return checker

    return _make_checker


class TestRightmoveEmailSensor:
    def test_no_emails_yields_no_run_requests(
        self,
        fake_imap: ImapResource,
        fake_cache: CacheResource,
        mock_checker: Callable[[list[RawAlertEmail]], MagicMock],
    ) -> None:
        checker = mock_checker([])
        with patch(
            "flathunt.defs.alert_stage.AlertInboxChecker",
            return_value=checker,
        ):
            ctx = dg.build_sensor_context(
                resources={"imap": fake_imap, "cache": fake_cache}
            )
            result = rightmove_email_pipeline.sensor(
                ctx, imap=fake_imap, cache=fake_cache
            )

        assert isinstance(result, dg.SensorResult)
        assert result.run_requests == []

    def test_run_request_carries_batched_message_ids(
        self,
        fake_imap: ImapResource,
        fake_cache: CacheResource,
        raw_email: RawAlertEmail,
        mock_checker: Callable[[list[RawAlertEmail]], MagicMock],
    ) -> None:
        # Given: a single unseen email
        # When: the sensor emits a run request
        # Then: the inline run_config carries the email's message_id under the
        #       rightmove_property_alerts op
        checker = mock_checker([raw_email])
        with patch(
            "flathunt.defs.alert_stage.AlertInboxChecker",
            return_value=checker,
        ):
            ctx = dg.build_sensor_context(
                resources={"imap": fake_imap, "cache": fake_cache}
            )
            result = rightmove_email_pipeline.sensor(
                ctx, imap=fake_imap, cache=fake_cache
            )

        assert isinstance(result, dg.SensorResult)
        assert result.run_requests is not None
        assert len(result.run_requests) == 1
        run_config = result.run_requests[0].run_config
        assert run_config["ops"]["rightmove_property_alerts"]["config"][
            "message_ids"
        ] == [raw_email.message_id]

    def test_emails_are_marked_seen_in_imap(
        self,
        fake_imap: ImapResource,
        fake_cache: CacheResource,
        raw_email: RawAlertEmail,
        mock_checker: Callable[[list[RawAlertEmail]], MagicMock],
    ) -> None:
        checker = mock_checker([raw_email])
        with patch(
            "flathunt.defs.alert_stage.AlertInboxChecker",
            return_value=checker,
        ):
            ctx = dg.build_sensor_context(
                resources={"imap": fake_imap, "cache": fake_cache}
            )
            rightmove_email_pipeline.sensor(ctx, imap=fake_imap, cache=fake_cache)

        checker.mark_seen.assert_called_once_with([raw_email.uid])
