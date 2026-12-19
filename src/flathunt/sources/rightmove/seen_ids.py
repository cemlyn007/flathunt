"""The record of which properties earlier map searches returned.

A search sorted by most recent can stop at a page it has seen in full.
"""

import sqlite3
from collections.abc import Iterable
from pathlib import Path

__all__ = ["SEEN_IDS_DB", "load_seen_ids", "save_seen_ids"]

SEEN_IDS_DB = "seen_property_ids.db"


def _open_seen_ids_db(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS seen_ids (property_id INTEGER PRIMARY KEY)"
    )
    conn.commit()
    return conn


def load_seen_ids(path: Path) -> frozenset[int]:
    with _open_seen_ids_db(path) as conn:
        rows = conn.execute("SELECT property_id FROM seen_ids").fetchall()
    return frozenset(row[0] for row in rows)


def save_seen_ids(path: Path, ids: Iterable[int]) -> None:
    with _open_seen_ids_db(path) as conn:
        conn.executemany(
            "INSERT OR IGNORE INTO seen_ids (property_id) VALUES (?)",
            [(pid,) for pid in ids],
        )
