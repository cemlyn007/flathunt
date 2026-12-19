"""Behaviour shared by the three notified assets: who gets emailed, and what is recorded.

Every test runs against all three pipelines. Email is intercepted at
``smtplib.SMTP`` and the database is inspected with raw SQL, so these tests pin
the observable contract (emails sent, rows in ``notified_properties.db``) and not
how the assets are put together. The database name, schema and key format are
spelled out literally on purpose: the live deployment depends on them, and
changing any of them would re-email every old property.
"""

import smtplib
import sqlite3
from collections.abc import Callable
from email.message import EmailMessage
from pathlib import Path
from typing import NamedTuple
from unittest.mock import MagicMock

import dagster as dg
import pytest

from flathunt.defs.resources import CacheResource, SmtpResource
from flathunt.defs.rightmove_email.notified import rightmove_notified_properties
from flathunt.defs.rightmove_search.notified import notified_properties
from flathunt.defs.zoopla.notified import zoopla_notified_properties
from flathunt.models import FinalProperty


class Pipeline(NamedTuple):
    asset: Callable[..., object]
    input_name: str
    source: str
    subject_prefix: str


SEARCH = Pipeline(notified_properties, "matched_properties", "rightmove", "Flathunt")
RIGHTMOVE_EMAIL = Pipeline(
    rightmove_notified_properties,
    "rightmove_email_matched_properties",
    "rightmove",
    "Flathunt (Rightmove)",
)
ZOOPLA = Pipeline(
    zoopla_notified_properties,
    "zoopla_matched_properties",
    "zoopla",
    "Flathunt (Zoopla)",
)

all_pipelines = pytest.mark.parametrize(
    "pipeline",
    [
        pytest.param(SEARCH, id="rightmove-search"),
        pytest.param(RIGHTMOVE_EMAIL, id="rightmove-email"),
        pytest.param(ZOOPLA, id="zoopla"),
    ],
)


@pytest.fixture
def smtp_server(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Replace ``smtplib.SMTP``; returns the server object the code talks to."""
    smtp_class = MagicMock()
    monkeypatch.setattr(smtplib, "SMTP", smtp_class)
    return smtp_class.return_value.__enter__.return_value


def _sent(smtp_server: MagicMock) -> list[EmailMessage]:
    return [call.args[0] for call in smtp_server.send_message.call_args_list]


def _html(message: EmailMessage) -> str:
    body = message.get_body(preferencelist=("html",))
    assert body is not None
    return body.get_content()


def _props(pipeline: Pipeline, *ids: int) -> list[FinalProperty]:
    return [
        FinalProperty(id=i, display_address=f"{i} Test Street", source=pipeline.source)
        for i in ids
    ]


def _run(
    pipeline: Pipeline,
    props: list[FinalProperty],
    data_dir: Path,
    to_addresses: tuple[str, ...] = ("a@example.com", "b@example.com"),
) -> dict[str, int]:
    """Run the asset and return its output metadata."""
    context = dg.build_asset_context()
    pipeline.asset(
        context=context,
        cache=CacheResource(data_dir=str(data_dir)),
        smtp=SmtpResource(
            host="smtp.invalid",
            username="user",
            password="not-a-real-password",
            from_address="flathunt@example.com",
            to_addresses=list(to_addresses),
        ),
        **{pipeline.input_name: props},
    )
    return dict(context.get_output_metadata("result") or {})


def _recorded(data_dir: Path) -> set[str]:
    db_path = data_dir / "notified_properties.db"
    if not db_path.exists():
        return set()
    with sqlite3.connect(db_path) as conn:
        return {row[0] for row in conn.execute("SELECT property_id FROM notified")}


def _seed_notified(data_dir: Path, *keys: str) -> None:
    with sqlite3.connect(data_dir / "notified_properties.db") as conn:
        conn.execute(
            "CREATE TABLE notified ("
            "property_id TEXT PRIMARY KEY, notified_at INTEGER NOT NULL)"
        )
        conn.executemany("INSERT INTO notified VALUES (?, 1)", [(k,) for k in keys])


@all_pipelines
def test_no_recipients_sends_and_records_nothing(
    pipeline: Pipeline, smtp_server: MagicMock, tmp_path: Path
) -> None:
    metadata = _run(pipeline, _props(pipeline, 1), tmp_path, to_addresses=())

    assert _sent(smtp_server) == []
    # Recording here would silently suppress the property once recipients are set.
    assert _recorded(tmp_path) == set()
    assert (metadata["total_count"], metadata["new_count"]) == (1, 0)


@all_pipelines
def test_nothing_matched_sends_and_records_nothing(
    pipeline: Pipeline, smtp_server: MagicMock, tmp_path: Path
) -> None:
    metadata = _run(pipeline, [], tmp_path)

    assert _sent(smtp_server) == []
    assert _recorded(tmp_path) == set()
    assert (metadata["total_count"], metadata["new_count"]) == (0, 0)


@all_pipelines
def test_everything_already_notified_sends_nothing(
    pipeline: Pipeline, smtp_server: MagicMock, tmp_path: Path
) -> None:
    keys = {f"{pipeline.source}:1", f"{pipeline.source}:2"}
    _seed_notified(tmp_path, *keys)

    metadata = _run(pipeline, _props(pipeline, 1, 2), tmp_path)

    assert _sent(smtp_server) == []
    assert _recorded(tmp_path) == keys
    assert (metadata["total_count"], metadata["new_count"]) == (2, 0)


@all_pipelines
def test_only_new_properties_are_emailed_and_recorded(
    pipeline: Pipeline, smtp_server: MagicMock, tmp_path: Path
) -> None:
    _seed_notified(tmp_path, f"{pipeline.source}:1")

    metadata = _run(pipeline, _props(pipeline, 1, 2, 3), tmp_path)

    (message,) = _sent(smtp_server)
    body = _html(message)
    assert "1 Test Street" not in body
    assert "2 Test Street" in body
    assert "3 Test Street" in body
    assert message["To"] == "a@example.com, b@example.com"
    assert message["From"] == "flathunt@example.com"
    assert _recorded(tmp_path) == {f"{pipeline.source}:{i}" for i in (1, 2, 3)}
    assert (metadata["total_count"], metadata["new_count"]) == (3, 2)


@all_pipelines
@pytest.mark.parametrize(
    ("ids", "already_notified"),
    [((), 0), ((3, 4), 0), ((1, 3), 1), ((1, 2), 2)],
    ids=["no-properties", "all-new", "some-new", "none-new"],
)
def test_already_notified_count_covers_only_this_runs_properties(
    pipeline: Pipeline,
    ids: tuple[int, ...],
    already_notified: int,
    smtp_server: MagicMock,
    tmp_path: Path,
) -> None:
    """Other properties in the shared database are not counted."""
    _seed_notified(
        tmp_path, f"{pipeline.source}:1", f"{pipeline.source}:2", "other:3", "other:4"
    )

    metadata = _run(pipeline, _props(pipeline, *ids), tmp_path)

    assert metadata == {
        "total_count": len(ids),
        "already_notified_count": already_notified,
        "new_count": len(ids) - already_notified,
    }


@all_pipelines
def test_second_run_does_not_email_again(
    pipeline: Pipeline, smtp_server: MagicMock, tmp_path: Path
) -> None:
    _run(pipeline, _props(pipeline, 1), tmp_path)
    _run(pipeline, _props(pipeline, 1), tmp_path)

    assert len(_sent(smtp_server)) == 1


@all_pipelines
def test_failed_send_records_nothing_and_is_retried(
    pipeline: Pipeline, smtp_server: MagicMock, tmp_path: Path
) -> None:
    _seed_notified(tmp_path, f"{pipeline.source}:1")
    smtp_server.send_message.side_effect = smtplib.SMTPServerDisconnected("boom")

    with pytest.raises(smtplib.SMTPServerDisconnected):
        _run(pipeline, _props(pipeline, 1, 2), tmp_path)
    assert _recorded(tmp_path) == {f"{pipeline.source}:1"}

    smtp_server.reset_mock(side_effect=True)
    smtp_server.send_message.side_effect = None
    _run(pipeline, _props(pipeline, 1, 2), tmp_path)
    (message,) = _sent(smtp_server)
    assert "2 Test Street" in _html(message)


@all_pipelines
@pytest.mark.parametrize(
    ("ids", "suffix"),
    [((1,), "1 new property"), ((1, 2), "2 new properties")],
    ids=["singular", "plural"],
)
def test_subject_line(
    pipeline: Pipeline,
    ids: tuple[int, ...],
    suffix: str,
    smtp_server: MagicMock,
    tmp_path: Path,
) -> None:
    _run(pipeline, _props(pipeline, *ids), tmp_path)

    (message,) = _sent(smtp_server)
    assert message["Subject"] == f"{pipeline.subject_prefix}: {suffix}"


def test_rightmove_pipelines_share_one_notification_history(
    smtp_server: MagicMock, tmp_path: Path
) -> None:
    """A flat already emailed by the search pipeline is not emailed again."""
    _run(SEARCH, _props(SEARCH, 1), tmp_path)
    _run(RIGHTMOVE_EMAIL, _props(RIGHTMOVE_EMAIL, 1), tmp_path)

    assert len(_sent(smtp_server)) == 1


def test_same_id_on_rightmove_and_zoopla_is_two_properties(
    smtp_server: MagicMock, tmp_path: Path
) -> None:
    _run(SEARCH, _props(SEARCH, 1), tmp_path)
    _run(ZOOPLA, _props(ZOOPLA, 1), tmp_path)

    assert len(_sent(smtp_server)) == 2
    assert _recorded(tmp_path) == {"rightmove:1", "zoopla:1"}


def _create_legacy_db(data_dir: Path) -> None:
    with sqlite3.connect(data_dir / "notified_properties.db") as conn:
        conn.execute(
            "CREATE TABLE notified ("
            "property_id INTEGER PRIMARY KEY, notified_at INTEGER NOT NULL)"
        )
        conn.execute("INSERT INTO notified VALUES (1, 1700000000)")


def test_legacy_integer_table_is_migrated(
    smtp_server: MagicMock, tmp_path: Path
) -> None:
    """Old bare ids become "rightmove:<id>", so old flats are not re-emailed."""
    _create_legacy_db(tmp_path)

    _run(SEARCH, _props(SEARCH, 1, 2), tmp_path)

    (message,) = _sent(smtp_server)
    assert "1 Test Street" not in _html(message)
    assert _recorded(tmp_path) == {"rightmove:1", "rightmove:2"}
    with sqlite3.connect(tmp_path / "notified_properties.db") as conn:
        columns = {
            row[1]: row[2] for row in conn.execute("PRAGMA table_info(notified)")
        }
        (kept_timestamp,) = conn.execute(
            "SELECT notified_at FROM notified WHERE property_id = 'rightmove:1'"
        ).fetchone()
        tables = [
            r[0]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        ]
    assert columns == {"property_id": "TEXT", "notified_at": "INTEGER"}
    assert kept_timestamp == 1700000000
    assert tables == ["notified"]


def test_legacy_migration_runs_only_once(
    smtp_server: MagicMock, tmp_path: Path
) -> None:
    """A second open must not prefix the ids again."""
    _create_legacy_db(tmp_path)

    _run(SEARCH, _props(SEARCH, 1), tmp_path)
    _run(SEARCH, _props(SEARCH, 1), tmp_path)

    assert _sent(smtp_server) == []
    assert _recorded(tmp_path) == {"rightmove:1"}
