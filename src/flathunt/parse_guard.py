"""State and rules behind the parsing guards.

Zoopla and Rightmove change their emails and pages without notice. A parser
that no longer matches returns nothing and the run still succeeds, so these
guards exist to notice, tell the owner, and keep the affected alert emails
until a fixed parser can read them. Nothing here depends on Dagster.
"""

import hashlib
import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

__all__ = [
    "GUARD_DB",
    "MAX_QUEUE_ATTEMPTS",
    "NOTIFICATION_INTERVAL",
    "PAGE_RETRY_INTERVAL",
    "RETRY_BATCH_INTERVAL",
    "RETRY_BATCH_SIZE",
    "STALE_QUEUE_INTERVAL",
    "UNREAD_HOLD",
    "ZERO_YIELD_STREAK",
    "FillReport",
    "IncompleteEmail",
    "ParseGuardStore",
    "TrackedEmail",
    "evaluate_fill",
    "source_fingerprint",
]

GUARD_DB = "parse_guard.db"

# At most one owner email per failing check in this many seconds.
NOTIFICATION_INTERVAL = 24 * 3600

# Kept alert emails are put back through the pipeline in small batches, so a
# backlog released by a parser fix cannot swamp a run with detail-page fetches.
RETRY_BATCH_SIZE = 25
RETRY_BATCH_INTERVAL = 25 * 60

# An email that was queued but whose run never reported back (the run failed
# or was killed) is queued again after this long, at most MAX_QUEUE_ATTEMPTS
# times in total.
STALE_QUEUE_INTERVAL = 24 * 3600
MAX_QUEUE_ATTEMPTS = 3

# A listing whose advert page could not be read is held back, and its alert
# email queued again this often, until the page is read or the listing has been
# waiting for UNREAD_HOLD. It is then let through on what its email card states.
PAGE_RETRY_INTERVAL = 3600
UNREAD_HOLD = 3 * 3600
# After this long a listing that is unread again starts a new wait.
_UNREAD_MEMORY = 24 * 3600

# This many alert emails in a row without a single listing fails the volume
# check, whatever the emails themselves appear to announce.
ZERO_YIELD_STREAK = 10
_YIELD_HISTORY = 50

# A fill-rate problem needs at least this many affected listings, so one
# bot-walled or odd listing in a small batch cannot fail a check.
MIN_AFFECTED = 3
MAX_FAILED_SHARE = 0.25
MAX_MISSING_SHARE = 0.25

_SCHEMA = """
CREATE TABLE IF NOT EXISTS alert_emails (
    source             TEXT NOT NULL,
    message_id         TEXT NOT NULL,
    subject            TEXT NOT NULL DEFAULT '',
    reason             TEXT NOT NULL DEFAULT '',
    parser_fingerprint TEXT,
    first_seen_at      REAL NOT NULL,
    queued_at          REAL,
    attempts           INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (source, message_id)
);
CREATE TABLE IF NOT EXISTS alert_yields (
    source         TEXT NOT NULL,
    message_id     TEXT NOT NULL,
    processed_at   REAL NOT NULL,
    property_count INTEGER NOT NULL,
    PRIMARY KEY (source, message_id)
);
CREATE TABLE IF NOT EXISTS unread_listings (
    source          TEXT NOT NULL,
    listing_id      TEXT NOT NULL,
    first_unread_at REAL NOT NULL,
    PRIMARY KEY (source, listing_id)
);
CREATE TABLE IF NOT EXISTS page_retries (
    source     TEXT NOT NULL,
    message_id TEXT NOT NULL,
    retry_at   REAL NOT NULL,
    attempts   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (source, message_id)
);
CREATE TABLE IF NOT EXISTS notifications (
    key     TEXT PRIMARY KEY,
    sent_at REAL NOT NULL
);
"""


def source_fingerprint(*modules: ModuleType) -> str:
    """Hash the source of the given modules.

    The value changes exactly when a parser's code changes, which is the one
    moment it is worth re-reading emails that parser could not handle.
    """
    digest = hashlib.sha256()
    for module in modules:
        if module.__file__ is None:
            raise ValueError(f"Module {module.__name__} has no source file")
        digest.update(Path(module.__file__).read_bytes())
    return digest.hexdigest()[:16]


@dataclass(frozen=True)
class TrackedEmail:
    """An alert email that has been queued but not yet fully parsed."""

    message_id: str
    subject: str
    reason: str
    # Fingerprint of the parser that was deployed when the email was last
    # queued, or that last failed to read it in full.
    parser_fingerprint: str | None
    first_seen_at: float
    # When it was last handed to a run; None once that run has reported back.
    queued_at: float | None
    attempts: int

    def is_due(self, fingerprint: str, now: float) -> bool:
        """Whether the email should be queued again.

        An email waiting on a run is queued again once that run is long
        overdue, up to MAX_QUEUE_ATTEMPTS times. After that, and for an email
        a run reported as incomplete, it waits for the parser to change, so
        the same code is never retried against the same email without end.
        """
        if self.queued_at is not None and self.attempts < MAX_QUEUE_ATTEMPTS:
            return now - self.queued_at >= STALE_QUEUE_INTERVAL
        return self.parser_fingerprint != fingerprint


@dataclass(frozen=True)
class IncompleteEmail:
    message_id: str
    subject: str
    reason: str


class ParseGuardStore:
    """SQLite-backed state for the parsing guards, kept beside the caches."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(path)
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "ParseGuardStore":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    # -- alert emails -----------------------------------------------------

    def tracked(self, source: str) -> list[TrackedEmail]:
        rows = self._conn.execute(
            "SELECT message_id, subject, reason, parser_fingerprint,"
            " first_seen_at, queued_at, attempts"
            " FROM alert_emails WHERE source = ?"
            " ORDER BY first_seen_at, message_id",
            (source,),
        ).fetchall()
        return [
            TrackedEmail(
                message_id=message_id,
                subject=subject,
                reason=reason,
                parser_fingerprint=parser_fingerprint,
                first_seen_at=first_seen_at,
                queued_at=queued_at,
                attempts=attempts,
            )
            for (
                message_id,
                subject,
                reason,
                parser_fingerprint,
                first_seen_at,
                queued_at,
                attempts,
            ) in rows
        ]

    def due_for_retry(
        self, source: str, fingerprint: str, now: float
    ) -> list[TrackedEmail]:
        """Tracked emails that should be queued again, oldest first."""
        return [e for e in self.tracked(source) if e.is_due(fingerprint, now)]

    def mark_queued(
        self, source: str, message_ids: Iterable[str], fingerprint: str, now: float
    ) -> None:
        """Record that these emails have been handed to a run.

        A page retry an email was waiting for stays scheduled until that run
        reports back through ``clear_page_retries``, in case the run fails.
        """
        message_ids = list(message_ids)
        self._conn.executemany(
            "UPDATE page_retries SET retry_at = ?, attempts = attempts + 1"
            " WHERE source = ? AND message_id = ?",
            [(now + PAGE_RETRY_INTERVAL, source, m) for m in message_ids],
        )
        self._conn.executemany(
            "INSERT INTO alert_emails"
            " (source, message_id, parser_fingerprint, first_seen_at,"
            "  queued_at, attempts)"
            " VALUES (?, ?, ?, ?, ?, 1)"
            " ON CONFLICT(source, message_id) DO UPDATE SET"
            "   parser_fingerprint = excluded.parser_fingerprint,"
            "   queued_at = excluded.queued_at, attempts = attempts + 1",
            [(source, m, fingerprint, now, now) for m in message_ids],
        )
        self._conn.commit()

    def settle(
        self,
        source: str,
        *,
        resolved_ids: Iterable[str],
        incomplete: Iterable[IncompleteEmail],
        fingerprint: str,
        now: float,
    ) -> None:
        """Record what a run made of the emails it was handed.

        Resolved emails are forgotten. Incomplete ones are kept against the
        parser that failed on them, to be queued again when it changes.
        """
        self._conn.executemany(
            "DELETE FROM alert_emails WHERE source = ? AND message_id = ?",
            [(source, message_id) for message_id in resolved_ids],
        )
        self._conn.executemany(
            "INSERT INTO alert_emails"
            " (source, message_id, subject, reason, parser_fingerprint,"
            "  first_seen_at, queued_at, attempts)"
            " VALUES (?, ?, ?, ?, ?, ?, NULL, 0)"
            " ON CONFLICT(source, message_id) DO UPDATE SET"
            "   subject = excluded.subject, reason = excluded.reason,"
            "   parser_fingerprint = excluded.parser_fingerprint,"
            "   queued_at = NULL, attempts = 0",
            [
                (source, e.message_id, e.subject, e.reason, fingerprint, now)
                for e in incomplete
            ],
        )
        self._conn.commit()

    # -- unread advert pages ----------------------------------------------

    def hold_unread(
        self, source: str, listing_ids: Iterable[str], now: float
    ) -> set[str]:
        """Return which of these unread listings should still be held back.

        The wait of a listing starts the first time it is passed here.
        """
        wanted = set(listing_ids)
        self._conn.execute(
            "DELETE FROM unread_listings WHERE first_unread_at <= ?",
            (now - _UNREAD_MEMORY,),
        )
        self._conn.executemany(
            "INSERT OR IGNORE INTO unread_listings"
            " (source, listing_id, first_unread_at) VALUES (?, ?, ?)",
            [(source, listing_id, now) for listing_id in wanted],
        )
        self._conn.commit()
        rows = self._conn.execute(
            "SELECT listing_id FROM unread_listings"
            " WHERE source = ? AND first_unread_at > ?",
            (source, now - UNREAD_HOLD),
        ).fetchall()
        return wanted & {row[0] for row in rows}

    def schedule_page_retry(
        self, source: str, message_ids: Iterable[str], retry_at: float
    ) -> None:
        """Have these emails queued again at ``retry_at``, to re-read their pages."""
        self._conn.executemany(
            "INSERT OR REPLACE INTO page_retries"
            " (source, message_id, retry_at) VALUES (?, ?, ?)",
            [(source, message_id, retry_at) for message_id in message_ids],
        )
        self._conn.commit()

    def clear_page_retries(self, source: str, message_ids: Iterable[str]) -> None:
        """Forget the page retries of these emails: a run has made them."""
        self._conn.executemany(
            "DELETE FROM page_retries WHERE source = ? AND message_id = ?",
            [(source, message_id) for message_id in message_ids],
        )
        self._conn.commit()

    def due_page_retries(self, source: str, now: float) -> list[str]:
        """Emails to queue again because of an unread page, longest due first.

        An email is given up after MAX_QUEUE_ATTEMPTS runs that never reported
        back.
        """
        rows = self._conn.execute(
            "SELECT message_id FROM page_retries"
            " WHERE source = ? AND retry_at <= ? AND attempts < ?"
            " ORDER BY retry_at, message_id",
            (source, now, MAX_QUEUE_ATTEMPTS),
        ).fetchall()
        return [row[0] for row in rows]

    # -- listing yield ----------------------------------------------------

    def record_yields(
        self, source: str, yields: Iterable[tuple[str, int]], now: float
    ) -> None:
        """Record how many listings each processed alert email produced."""
        self._conn.executemany(
            "INSERT INTO alert_yields"
            " (source, message_id, processed_at, property_count)"
            " VALUES (?, ?, ?, ?)"
            " ON CONFLICT(source, message_id) DO UPDATE SET"
            "   processed_at = excluded.processed_at,"
            "   property_count = excluded.property_count",
            [(source, message_id, now, count) for message_id, count in yields],
        )
        self._conn.execute(
            "DELETE FROM alert_yields WHERE source = ? AND rowid NOT IN ("
            "  SELECT rowid FROM alert_yields WHERE source = ?"
            "  ORDER BY processed_at DESC, rowid DESC LIMIT ?)",
            (source, source, _YIELD_HISTORY),
        )
        self._conn.commit()

    def recent_yields(self, source: str, limit: int) -> list[int]:
        """Listing counts of the most recently processed alert emails."""
        rows = self._conn.execute(
            "SELECT property_count FROM alert_yields WHERE source = ?"
            " ORDER BY processed_at DESC, rowid DESC LIMIT ?",
            (source, limit),
        ).fetchall()
        return [row[0] for row in rows]

    # -- owner notifications ----------------------------------------------

    def notification_due(self, key: str, now: float) -> bool:
        row = self._conn.execute(
            "SELECT sent_at FROM notifications WHERE key = ?", (key,)
        ).fetchone()
        return row is None or now - row[0] >= NOTIFICATION_INTERVAL

    def record_notification(self, key: str, now: float) -> None:
        self._conn.execute(
            "INSERT INTO notifications (key, sent_at) VALUES (?, ?)"
            " ON CONFLICT(key) DO UPDATE SET sent_at = excluded.sent_at",
            (key, now),
        )
        self._conn.commit()


@dataclass(frozen=True)
class FillReport:
    """How completely a batch of fetched detail pages was parsed."""

    attempted: int
    failed: int
    missing: Mapping[str, int]
    problems: Sequence[str]

    @property
    def parsed(self) -> int:
        return self.attempted - self.failed

    @property
    def passed(self) -> bool:
        return not self.problems


def _exceeds(affected: int, total: int, max_share: float) -> bool:
    return affected >= MIN_AFFECTED and affected > max_share * total


def evaluate_fill(
    *,
    attempted: int,
    failed: int,
    missing: Mapping[str, int],
    max_missing_share: Mapping[str, float] | None = None,
) -> FillReport:
    """Judge a batch of detail pages against the fill-rate thresholds.

    Args:
        attempted: Listings whose detail page was wanted.
        failed: Of those, how many could not be fetched or parsed at all.
        missing: For each core field, how many of the parsed listings lack it.
        max_missing_share: Per-field overrides of the tolerated missing share.

    Returns:
        The counts, plus a description of every threshold that was exceeded.
        A problem needs both a share above the threshold and at least
        MIN_AFFECTED affected listings, so batches of one or two never fail.
    """
    overrides = max_missing_share or {}
    parsed = attempted - failed
    problems: list[str] = []
    if _exceeds(failed, attempted, MAX_FAILED_SHARE):
        problems.append(
            f"{failed} of {attempted} detail pages could not be fetched or parsed"
        )
    for field, count in missing.items():
        if _exceeds(count, parsed, overrides.get(field, MAX_MISSING_SHARE)):
            problems.append(f"{count} of {parsed} parsed listings have no {field}")
    return FillReport(
        attempted=attempted, failed=failed, missing=dict(missing), problems=problems
    )
