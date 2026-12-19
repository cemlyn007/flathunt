"""The record of which properties have already been emailed.

The live deployment depends on the database name, its schema and the
``{source}:{id}`` key format: changing any of them re-emails every old property.
"""

import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    # flathunt.models pulls in Dagster through the Anthropic extraction module.
    from flathunt.models import FinalProperty

__all__ = [
    "NOTIFIED_IDS_DB",
    "load_notified_ids",
    "property_key",
    "save_notified_ids",
]

NOTIFIED_IDS_DB = "notified_properties.db"


def _open_db(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS notified ("
        "  property_id TEXT PRIMARY KEY,"
        "  notified_at INTEGER NOT NULL"
        ")"
    )
    _migrate_notified_to_text_pk(conn)
    conn.commit()
    return conn


def _migrate_notified_to_text_pk(conn: sqlite3.Connection) -> None:
    """Migrate legacy `notified` table where property_id was INTEGER PRIMARY KEY.

    Why: pre-source-prefix versions stored bare rightmove ids; the new key format is
    "{source}:{id}". Inserting a string into an INTEGER PRIMARY KEY raises
    IntegrityError("datatype mismatch"). Rewrite the table once and prefix existing
    rows with "rightmove:" (the only source the legacy code populated).
    """
    pk_type = next(
        (
            row[2]
            for row in conn.execute("PRAGMA table_info(notified)")
            if row[1] == "property_id"
        ),
        None,
    )
    if pk_type != "INTEGER":
        return
    conn.executescript(
        """
        CREATE TABLE notified_new (
            property_id TEXT PRIMARY KEY,
            notified_at INTEGER NOT NULL
        );
        INSERT INTO notified_new (property_id, notified_at)
            SELECT 'rightmove:' || property_id, notified_at FROM notified;
        DROP TABLE notified;
        ALTER TABLE notified_new RENAME TO notified;
        """
    )


def load_notified_ids(path: Path) -> set[str]:
    with _open_db(path) as conn:
        rows = conn.execute("SELECT property_id FROM notified").fetchall()
    return {row[0] for row in rows}


def save_notified_ids(path: Path, ids: list[str]) -> None:
    now = int(datetime.now(tz=UTC).timestamp())
    with _open_db(path) as conn:
        conn.executemany(
            "INSERT OR IGNORE INTO notified (property_id, notified_at) VALUES (?, ?)",
            [(pid, now) for pid in ids],
        )


def property_key(prop: "FinalProperty") -> str:
    return f"{prop.source}:{prop.id}"
