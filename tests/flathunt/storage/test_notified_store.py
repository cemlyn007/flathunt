"""Direct tests for the notified-ID store.

The legacy-table migration and the database layout are pinned end to end by
``defs/notification/test_notified.py``; these cover what that suite does not.
"""

import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from flathunt.listings.model import Listing, Source
from flathunt.storage.notified_store import (
    NOTIFIED_IDS_DB,
    load_notified_ids,
    property_key,
    save_notified_ids,
)


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / NOTIFIED_IDS_DB


def test_database_name_is_unchanged() -> None:
    assert NOTIFIED_IDS_DB == "notified_properties.db"


@pytest.mark.parametrize("source", ["rightmove", "zoopla"])
def test_property_key_is_source_and_id(source: Source) -> None:
    prop = Listing(id=42, display_address="1 Test Street", source=source)

    assert property_key(prop) == f"{source}:42"


def test_first_load_creates_the_data_dir_and_finds_nothing(tmp_path: Path) -> None:
    db_path = tmp_path / "missing" / "data" / NOTIFIED_IDS_DB

    assert load_notified_ids(db_path) == set()
    assert db_path.exists()


def test_saved_ids_accumulate(db_path: Path) -> None:
    save_notified_ids(db_path, ["rightmove:1", "zoopla:1"])
    save_notified_ids(db_path, ["rightmove:2"])

    assert load_notified_ids(db_path) == {"rightmove:1", "rightmove:2", "zoopla:1"}


def test_saving_an_id_again_keeps_the_first_timestamp(db_path: Path) -> None:
    save_notified_ids(db_path, ["rightmove:1"])
    with sqlite3.connect(db_path) as conn:
        conn.execute("UPDATE notified SET notified_at = 1700000000")

    save_notified_ids(db_path, ["rightmove:1", "rightmove:2", "rightmove:2"])

    with sqlite3.connect(db_path) as conn:
        rows = dict(conn.execute("SELECT property_id, notified_at FROM notified"))
    assert rows.keys() == {"rightmove:1", "rightmove:2"}
    assert rows["rightmove:1"] == 1700000000
    assert rows["rightmove:2"] > 1700000000


def test_saving_migrates_a_legacy_table_first(db_path: Path) -> None:
    """A string key cannot be inserted into the legacy INTEGER primary key."""
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "CREATE TABLE notified ("
            "property_id INTEGER PRIMARY KEY, notified_at INTEGER NOT NULL)"
        )
        conn.execute("INSERT INTO notified VALUES (1, 1700000000)")

    save_notified_ids(db_path, ["zoopla:1"])

    assert load_notified_ids(db_path) == {"rightmove:1", "zoopla:1"}


def test_store_does_not_import_dagster() -> None:
    code = "import sys, flathunt.storage.notified_store; sys.exit('dagster' in sys.modules)"

    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0
