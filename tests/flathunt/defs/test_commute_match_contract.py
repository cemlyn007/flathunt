"""Contract shared by the three assets that match listings on commute time.

Each test runs against every asset, so the pipelines cannot drift apart. Only
the TfL request itself (``fetch_journey_results``) is replaced: the journey
cache is a real SQLite file in ``tmp_path``.
"""

import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any
from unittest.mock import patch

import dagster as dg
import pytest

import rightmove.models
from flathunt.cache import ModelCache
from flathunt.defs.resources import CacheResource, QueriesResource, TflResource
from flathunt.defs.rightmove_email.matched_ids import rightmove_email_matched_ids
from flathunt.defs.rightmove_search.matched import matched_property_ids
from flathunt.defs.zoopla.matched_ids import zoopla_matched_ids
from flathunt.listings.model import Listing
from flathunt.models import MatchedProperty
from tests.flathunt.defs.gate_helpers import drain_gate
from zoopla.models import ZooplaListingDetail

# (listing ID, latitude, longitude)
type Place = tuple[int, float | None, float | None]
# (from_lon, from_lat, to_lon, to_lat)
type Journey = tuple[float, float, float, float]

BANK = {"lon": -0.09, "lat": 51.51, "max_duration": 30.0}
SOHO = {"lon": -0.13, "lat": 51.52, "max_duration": 40.0}


def _zoopla(place: Place) -> ZooplaListingDetail:
    listing_id, latitude, longitude = place
    return ZooplaListingDetail.model_construct(
        listing_id=str(listing_id), latitude=latitude, longitude=longitude
    )


def _rightmove_email(place: Place) -> Listing:
    listing_id, latitude, longitude = place
    return Listing(
        id=listing_id,
        source="rightmove",
        display_address="1 Test Street",
        latitude=latitude,
        longitude=longitude,
    )


def _rightmove_search(place: Place) -> rightmove.models.MapProperty:
    listing_id, latitude, longitude = place
    return rightmove.models.MapProperty.model_construct(
        id=listing_id,
        location=rightmove.models.Location.model_construct(
            latitude=latitude, longitude=longitude
        ),
    )


type Pipeline = tuple[Any, str, Callable[[Place], Any]]

ZOOPLA = pytest.param(
    (zoopla_matched_ids, "zoopla_candidate_properties", _zoopla), id="zoopla"
)
RIGHTMOVE_EMAIL = pytest.param(
    (
        rightmove_email_matched_ids,
        "rightmove_email_candidate_properties",
        _rightmove_email,
    ),
    id="rightmove_email",
)
RIGHTMOVE_SEARCH = pytest.param(
    (matched_property_ids, "candidate_properties", _rightmove_search),
    id="rightmove_search",
)

all_pipelines = pytest.mark.parametrize(
    "pipeline", [ZOOPLA, RIGHTMOVE_EMAIL, RIGHTMOVE_SEARCH]
)
# A Rightmove search result always has a location, so only the email pipelines
# can produce a listing without coordinates.
email_pipelines = pytest.mark.parametrize("pipeline", [ZOOPLA, RIGHTMOVE_EMAIL])


def _run(
    pipeline: Pipeline,
    places: list[Place],
    tmp_path: Path,
    *,
    queries: list[dict[str, float]],
    journeys: Mapping[Journey, int | None] | None = None,
) -> list[dg.Output | dg.AssetObservation]:
    """Run one asset and return its events.

    A journey missing from ``journeys`` fails the test with a ``KeyError``, so
    each test states every TfL request it expects.
    """
    asset, input_name, build = pipeline
    durations = journeys or {}

    async def fetch(_client: object, *journey: float) -> int | None:  # ruff: ignore[unused-async]
        lon, lat, to_lon, to_lat = journey
        return durations[lon, lat, to_lon, to_lat]

    with patch("flathunt.property_search.fetch_journey_results", new=fetch):
        return list(
            asset(
                context=dg.build_asset_context(),
                queries=QueriesResource(queries=queries),
                tfl_resource=TflResource(api_key="fake-api-key"),
                cache=CacheResource(data_dir=str(tmp_path)),
                **{input_name: [build(place) for place in places]},
            )
        )


def _matched(
    events: list[dg.Output | dg.AssetObservation],
) -> list[tuple[int, list[int | None]]]:
    value: list[MatchedProperty] = drain_gate(events)[0]
    return [(m.property_id, m.commute_durations) for m in value]


@all_pipelines
def test_keeps_listings_within_every_limit(pipeline: Pipeline, tmp_path: Path) -> None:
    """A duration equal to the limit passes; one over any single limit rejects."""
    events = _run(
        pipeline,
        [(1, 51.1, -0.1), (2, 51.2, -0.2), (3, 51.3, -0.3)],
        tmp_path,
        queries=[BANK, SOHO],
        journeys={
            (-0.1, 51.1, -0.09, 51.51): 30,
            (-0.1, 51.1, -0.13, 51.52): 40,
            (-0.2, 51.2, -0.09, 51.51): 10,
            (-0.2, 51.2, -0.13, 51.52): 41,
            (-0.3, 51.3, -0.09, 51.51): 12,
            (-0.3, 51.3, -0.13, 51.52): 13,
        },
    )

    assert _matched(events) == [(1, [30, 40]), (3, [12, 13])]
    [output] = events
    assert isinstance(output, dg.Output)
    assert {k: v.value for k, v in output.metadata.items()} == {
        "candidate_count": 3,
        "matched_count": 2,
    }


@all_pipelines
def test_unknown_duration_never_rejects(pipeline: Pipeline, tmp_path: Path) -> None:
    """An unknown duration is kept as None, but a known one over the limit still rejects."""
    events = _run(
        pipeline,
        [(1, 51.1, -0.1), (2, 51.2, -0.2)],
        tmp_path,
        queries=[BANK, SOHO],
        journeys={
            (-0.1, 51.1, -0.09, 51.51): None,
            (-0.1, 51.1, -0.13, 51.52): 20,
            (-0.2, 51.2, -0.09, 51.51): None,
            (-0.2, 51.2, -0.13, 51.52): 90,
        },
    )

    assert _matched(events) == [(1, [None, 20])]


@email_pipelines
@pytest.mark.parametrize(
    ("latitude", "longitude"), [(None, None), (51.1, None), (None, -0.1)]
)
def test_listing_without_coordinates_is_kept(
    pipeline: Pipeline,
    latitude: float | None,
    longitude: float | None,
    tmp_path: Path,
) -> None:
    """It is kept with empty durations, ahead of the listings that were looked up."""
    events = _run(
        pipeline,
        [(1, 51.1, -0.1), (2, latitude, longitude)],
        tmp_path,
        queries=[BANK],
        journeys={(-0.1, 51.1, -0.09, 51.51): 20},
    )

    assert _matched(events) == [(2, []), (1, [20])]


@all_pipelines
def test_no_destinations_keeps_everything(pipeline: Pipeline, tmp_path: Path) -> None:
    events = _run(pipeline, [(1, 51.1, -0.1), (2, 51.2, -0.2)], tmp_path, queries=[])

    assert _matched(events) == [(1, []), (2, [])]


@all_pipelines
def test_nothing_matched_emits_only_an_observation(
    pipeline: Pipeline, tmp_path: Path
) -> None:
    """With no output, Dagster skips the downstream steps."""
    events = _run(
        pipeline,
        [(1, 51.1, -0.1)],
        tmp_path,
        queries=[BANK],
        journeys={(-0.1, 51.1, -0.09, 51.51): 31},
    )

    [observation] = events
    assert isinstance(observation, dg.AssetObservation)
    assert {k: v.value for k, v in observation.metadata.items()} == {
        "candidate_count": 1,
        "matched_count": 0,
    }


@all_pipelines
def test_no_candidates_emits_only_an_observation(
    pipeline: Pipeline, tmp_path: Path
) -> None:
    [observation] = _run(pipeline, [], tmp_path, queries=[BANK])

    assert isinstance(observation, dg.AssetObservation)
    assert {k: v.value for k, v in observation.metadata.items()} == {
        "candidate_count": 0,
        "matched_count": 0,
    }


@all_pipelines
def test_reads_existing_journey_cache_entries(
    pipeline: Pipeline, tmp_path: Path
) -> None:
    """The file name and key format are fixed: a live deployment has entries."""
    cache: ModelCache[int | None] = ModelCache(
        int | None, tmp_path / "journey_cache.db"
    )
    cache.update([(json.dumps({"from": [-0.1, 51.1], "to": [-0.09, 51.51]}), 17)])

    events = _run(pipeline, [(1, 51.1, -0.1)], tmp_path, queries=[BANK], journeys={})

    assert _matched(events) == [(1, [17])]
