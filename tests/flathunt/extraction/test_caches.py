"""File names and lifetime of the extraction caches."""

import time
from unittest.mock import patch

import pytest

from flathunt.extraction.caches import open_extraction_caches
from flathunt.extraction.models import ExtractedPropertyInfo, FloorPlanResult

_DAY = 24 * 3600


class TestOpenExtractionCaches:
    def test_file_names(self, tmp_path) -> None:
        open_extraction_caches(tmp_path)
        open_extraction_caches(tmp_path, prefix="zoopla_")
        assert {p.name for p in tmp_path.glob("*.db")} == {
            "floor_plan_cache.db",
            "description_cache.db",
            "zoopla_floor_plan_cache.db",
            "zoopla_description_cache.db",
        }

    def test_entries_are_shared_within_a_prefix_only(self, tmp_path) -> None:
        caches = open_extraction_caches(tmp_path)
        caches.floor_plan.update([("1", FloorPlanResult(total_sqm=59.0))])
        caches.description.update([("1", ExtractedPropertyInfo(bedrooms=2))])

        reopened = open_extraction_caches(tmp_path)
        assert reopened.floor_plan.get("1") == FloorPlanResult(total_sqm=59.0)
        assert reopened.description.get("1") == ExtractedPropertyInfo(bedrooms=2)

        zoopla = open_extraction_caches(tmp_path, prefix="zoopla_")
        with pytest.raises(KeyError):
            zoopla.floor_plan.get("1")
        with pytest.raises(KeyError):
            zoopla.description.get("1")

    def test_entries_last_thirty_days(self, tmp_path) -> None:
        caches = open_extraction_caches(tmp_path)
        caches.floor_plan.update([("1", FloorPlanResult())])
        caches.description.update([("1", ExtractedPropertyInfo())])
        now = time.time()

        with patch("flathunt.storage.cache.time.time", return_value=now + 29 * _DAY):
            caches.floor_plan.get("1")
            caches.description.get("1")
        with patch("flathunt.storage.cache.time.time", return_value=now + 31 * _DAY):
            with pytest.raises(KeyError):
                caches.floor_plan.get("1")
            with pytest.raises(KeyError):
                caches.description.get("1")
