"""The alert-inbox checker, against a fake IMAP connection."""

import re
from collections.abc import Iterator
from datetime import UTC, datetime
from email.message import EmailMessage
from pathlib import Path
from typing import Any
from unittest.mock import patch

import dagster as dg
import pytest

from flathunt.defs.resources import CacheResource, ImapResource
from flathunt.defs.rightmove_email.alerts import rightmove_email_sensor
from flathunt.defs.zoopla.alerts import zoopla_email_sensor
from flathunt.sources.alert_inbox import AlertInboxChecker

_RIGHTMOVE_SENDER = "alert.rightmove.co.uk"
_ZOOPLA_SENDER = "propertyalerts"


def _message(message_id: str, from_address: str, date: str | None) -> bytes:
    msg = EmailMessage()
    msg["Message-ID"] = message_id
    msg["From"] = from_address
    msg["Subject"] = f"Alert {message_id}"
    if date is not None:
        msg["Date"] = date
    msg.set_content("body")
    return msg.as_bytes()


class _FakeConnection:
    """Answers the IMAP commands the checker sends, as a real server would."""

    def __init__(self) -> None:
        date = "Mon, 01 Jun 2026 10:00:00 +0100"
        self.messages = {
            "11": _message("<rm@x>", "Rightmove <a@alert.rightmove.co.uk>", date),
            "12": _message("<z1@x>", "Zoopla <propertyalerts@zoopla.co.uk>", date),
            "13": _message("<z2@x>", "Zoopla <propertyalerts@zoopla.co.uk>", date),
            "14": _message("<other@x>", "Someone <someone@example.com>", date),
        }
        self.seen: set[str] = set()
        self.commands: list[tuple[str, ...]] = []
        self.session: list[tuple[Any, ...]] = []
        self.failing_command: str | None = None

    def login(self, username: str, password: str) -> None:
        self.session.append(("login", username, password))

    def select(self, mailbox: str, readonly: bool) -> None:
        self.session.append(("select", mailbox, readonly))

    def close(self) -> None:
        self.session.append(("close",))

    def logout(self) -> None:
        self.session.append(("logout",))

    def uid(self, command: str, *args: str) -> tuple[str, list[Any]]:
        self.commands.append((command, *args))
        if command == self.failing_command:
            return "NO", [None]
        if command == "SEARCH":
            return "OK", [" ".join(self._search(*args)).encode()]
        if command == "FETCH":
            return "OK", self._fetch(args[0])
        if command == "STORE":
            self.seen |= set(args[0].split(","))
            return "OK", [None]
        raise ValueError(f"Unexpected IMAP command {command}")

    def _search(self, *criteria: str) -> list[str]:
        if criteria[0] == "HEADER":
            _, name, value = criteria
            return [
                uid
                for uid, raw in self.messages.items()
                if f"{name}: {value}".encode() in raw
            ]
        unseen, sender = criteria
        match = re.fullmatch(r'FROM "(.+)"', sender)
        if unseen != "UNSEEN" or match is None:
            raise ValueError(f"Unexpected SEARCH criteria {criteria}")
        return [
            uid
            for uid, raw in self.messages.items()
            if uid not in self.seen
            and re.search(
                rf"^From: .*{re.escape(match[1])}".encode(), raw, re.MULTILINE
            )
        ]

    def _fetch(self, uid_list: str) -> list[Any]:
        response: list[Any] = []
        for i, uid in enumerate(uid_list.split(","), start=1):
            raw = self.messages[uid]
            header = f"{i} (UID {uid} RFC822 {{{len(raw)}}}".encode()
            response += [(header, raw), b")"]
        return response


@pytest.fixture
def connection() -> Iterator[_FakeConnection]:
    fake = _FakeConnection()
    with patch("flathunt.sources.alert_inbox.imaplib.IMAP4_SSL", return_value=fake):
        yield fake


def _checker(sender: str = _ZOOPLA_SENDER) -> AlertInboxChecker:
    return AlertInboxChecker(
        "imap.example.com", 993, "user", "pass", "Flat Alerts", sender=sender
    )


@pytest.mark.parametrize(
    ("sender", "expected"),
    [
        (_RIGHTMOVE_SENDER, {"11": "<rm@x>"}),
        (_ZOOPLA_SENDER, {"12": "<z1@x>", "13": "<z2@x>"}),
    ],
)
def test_unseen_alerts_are_limited_to_the_sender(
    connection: _FakeConnection, sender: str, expected: dict[str, str]
) -> None:
    # Given  a mailbox holding both sites' alerts and an unrelated email
    # When   unseen alerts are fetched for one sender
    with _checker(sender) as checker:
        emails = checker.fetch_unseen_alerts()

    # Then   only that sender's emails come back, with their own UIDs
    assert connection.commands[0] == ("SEARCH", "UNSEEN", f'FROM "{sender}"')
    assert {e.uid: e.message_id for e in emails} == expected
    for raw_email in emails:
        assert raw_email.subject == f"Alert {raw_email.message_id}"
        assert raw_email.received_at == datetime(2026, 6, 1, 9, tzinfo=UTC)
        assert raw_email.raw_bytes == connection.messages[raw_email.uid]


@pytest.mark.parametrize(
    ("sensor", "sender"),
    [
        (rightmove_email_sensor, _RIGHTMOVE_SENDER),
        (zoopla_email_sensor, _ZOOPLA_SENDER),
    ],
    ids=["rightmove", "zoopla"],
)
def test_each_sensor_searches_for_its_own_sender(
    connection: _FakeConnection, tmp_path: Path, sensor: Any, sender: str
) -> None:
    imap = ImapResource(host="imap.example.com", username="user", password="pass")
    cache = CacheResource(data_dir=str(tmp_path))
    ctx = dg.build_sensor_context(resources={"imap": imap, "cache": cache})

    sensor(ctx, imap=imap, cache=cache)

    assert connection.commands[0] == ("SEARCH", "UNSEEN", f'FROM "{sender}"')


def test_no_unseen_alerts_fetches_nothing(connection: _FakeConnection) -> None:
    connection.seen = set(connection.messages)

    with _checker() as checker:
        assert checker.fetch_unseen_alerts() == []

    assert [command for command, *_ in connection.commands] == ["SEARCH"]


def test_fetch_by_message_id_returns_that_email(connection: _FakeConnection) -> None:
    # Given  an alert that has already been read
    connection.seen = {"13"}

    # When   it is fetched by its message ID
    with _checker() as checker:
        raw_email = checker.fetch_by_message_id("<z2@x>")

    # Then   the whole email comes back
    assert raw_email.uid == "13"
    assert raw_email.message_id == "<z2@x>"
    assert raw_email.subject == "Alert <z2@x>"
    assert raw_email.received_at == datetime(2026, 6, 1, 9, tzinfo=UTC)
    assert raw_email.raw_bytes == connection.messages["13"]


def test_missing_message_id_raises_key_error(connection: _FakeConnection) -> None:
    with _checker() as checker, pytest.raises(KeyError, match="<gone@x>"):
        checker.fetch_by_message_id("<gone@x>")


def test_marked_emails_are_no_longer_unseen(connection: _FakeConnection) -> None:
    with _checker() as checker:
        checker.mark_seen(["12", "13"])

        assert connection.commands == [("STORE", "12,13", "+FLAGS", r"(\Seen)")]
        assert checker.fetch_unseen_alerts() == []


def test_marking_no_emails_sends_nothing(connection: _FakeConnection) -> None:
    with _checker() as checker:
        checker.mark_seen([])

    assert connection.commands == []


@pytest.mark.parametrize("command", ["SEARCH", "FETCH", "STORE"])
def test_rejected_command_raises(connection: _FakeConnection, command: str) -> None:
    connection.failing_command = command

    with _checker() as checker, pytest.raises(RuntimeError, match=f"{command} failed"):
        if command == "STORE":
            checker.mark_seen(["12"])
        else:
            checker.fetch_unseen_alerts()


def test_session_is_opened_and_closed(connection: _FakeConnection) -> None:
    with _checker():
        pass

    assert connection.session == [
        ("login", "user", "pass"),
        ("select", '"Flat Alerts"', False),
        ("close",),
        ("logout",),
    ]


def test_use_outside_a_context_manager_is_rejected() -> None:
    with pytest.raises(RuntimeError, match="Not connected"):
        _checker().fetch_unseen_alerts()


def test_undated_email_gets_the_current_time(connection: _FakeConnection) -> None:
    connection.messages = {
        "12": _message("<z1@x>", "propertyalerts@zoopla.co.uk", date=None)
    }
    before = datetime.now(UTC)

    with _checker() as checker:
        (raw_email,) = checker.fetch_unseen_alerts()

    assert before <= raw_email.received_at <= datetime.now(UTC)
