"""What the deployed definitions contain, and what loading them costs.

The parsing guards must actually run: a check outside every job is silent.
"""

import importlib
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest

import flathunt.defs.paths

_RESOURCES_YAML = """\
cache:
  data_dir: {data_dir}
queries:
  queries: []
smtp:
  to_addresses: []
search_criteria: {{}}
"""

_ZOOPLA_CHECKS = {
    "zoopla_alerts_fully_parsed",
    "zoopla_alerts_yield_listings",
    "zoopla_details_filled",
}
_RIGHTMOVE_CHECKS = {
    "rightmove_alerts_fully_parsed",
    "rightmove_alerts_yield_listings",
    "rightmove_details_filled",
}


@pytest.fixture
def definitions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[ModuleType]:
    """Import flathunt.definitions against a throwaway resources.yaml."""
    (tmp_path / "resources.yaml").write_text(
        _RESOURCES_YAML.format(data_dir=tmp_path / "cache")
    )
    monkeypatch.setattr(flathunt.defs.paths, "REPO_ROOT", tmp_path)
    sys.modules.pop("flathunt.definitions", None)
    yield importlib.import_module("flathunt.definitions")
    sys.modules.pop("flathunt.definitions", None)


def _check_names(definitions: ModuleType, job_name: str) -> set[str]:
    job = definitions.defs.resolve_job_def(job_name)
    return {key.name for key in job.asset_layer.asset_graph.asset_check_keys}


@pytest.mark.parametrize(
    ("job_name", "expected"),
    [
        ("zoopla", _ZOOPLA_CHECKS),
        ("rightmove_email", _RIGHTMOVE_CHECKS),
        ("flathunt", _ZOOPLA_CHECKS | _RIGHTMOVE_CHECKS),
    ],
)
def test_job_runs_its_parsing_checks(
    definitions: ModuleType, job_name: str, expected: set[str]
) -> None:
    # Given  the deployed definitions
    # When   a job launched by the email sensors or the daily schedule resolves
    # Then   it executes every guard for the site it covers
    assert _check_names(definitions, job_name) == expected


def test_email_sensors_can_reach_the_guard_state(definitions: ModuleType) -> None:
    # Given  the deployed definitions
    # When   the email sensors are looked up
    # Then   each declares the cache resource that holds the guard ledger
    for name in ("zoopla_email_sensor", "rightmove_email_sensor"):
        sensor = definitions.defs.resolve_sensor_def(name)
        assert {"imap", "cache"} <= set(sensor.required_resource_keys)


def test_definitions_load_no_heavy_modules(tmp_path: Path) -> None:
    """Every Dagster process loads them, dozens of times a day on a Raspberry Pi."""
    (tmp_path / "resources.yaml").write_text(
        _RESOURCES_YAML.format(data_dir=tmp_path / "cache")
    )
    code = (
        "import pathlib, sys, flathunt.defs.paths;"
        "flathunt.defs.paths.REPO_ROOT = pathlib.Path(sys.argv[1]);"
        "import flathunt.definitions;"
        "print({'anthropic', 'geopandas', 'pandas'} & set(sys.modules))"
    )
    loaded = subprocess.run(
        [sys.executable, "-c", code, str(tmp_path)],
        capture_output=True,
        text=True,
        check=True,
    )

    assert loaded.stdout.strip() == "set()"
