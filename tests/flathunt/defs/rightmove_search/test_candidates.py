"""What is particular to the search pipeline's candidates.

The photo, floor-plan and size rules are covered by ``test_listing_filter_contract``.
"""

import sqlite3
from pathlib import Path
from unittest.mock import AsyncMock, patch

import dagster as dg
import pydantic
from shapely.geometry import box

import rightmove.models
from flathunt.defs.resources import CacheResource, SearchCriteriaResource
from flathunt.defs.rightmove_search.candidates import (
    _is_candidate,
    candidate_properties,
)
from flathunt.sources.rightmove.convert import from_rightmove_map
from tests.flathunt.defs.gate_helpers import drain_gate

_AREA = box(531_500, 179_000, 532_500, 180_000)


def _map_property(
    id: int, *, number_of_images: int = 5
) -> rightmove.models.MapProperty:
    return rightmove.models.MapProperty.model_validate({
        "id": id,
        "location": {"latitude": 51.5, "longitude": -0.1},
        "bedrooms": None,
        "bathrooms": None,
        "displaySize": None,
        "numberOfImages": number_of_images,
        "numberOfFloorplans": 1,
        "summary": "",
        "displayAddress": f"{id} Test Street",
        "images": [],
        "propertyImages": {"images": [], "mainImageSrc": "", "mainMapImageSrc": ""},
        "price": {"amount": 500_000, "frequency": "not specified"},
        "premiumListing": False,
        "featuredProperty": False,
        "customer": {
            "development": False,
            "commercial": False,
            "buildToRentBenefits": [],
        },
        "auction": False,
        "propertyUrl": f"/properties/{id}",
        "channel": "BUY",
        "saved": False,
        "onlineViewingsAvailable": False,
        "lozengeModel": {"matchingLozenges": []},
    })


def test_a_result_without_a_url_is_rejected() -> None:
    prop = _map_property(1)
    criteria = SearchCriteriaResource()

    assert _is_candidate(prop, criteria)
    assert not _is_candidate(prop.model_copy(update={"property_url": None}), criteria)


def test_tile_cache_keeps_unfiltered_map_results(tmp_path: Path) -> None:
    """The live deployment has such entries; only the output is converted."""
    kept, rejected = _map_property(1), _map_property(2, number_of_images=0)
    with patch(
        "flathunt.sources.rightmove.map_search.get_property_ids_in_area",
        AsyncMock(return_value=[kept, rejected]),
    ) as fetch:
        runs = [
            drain_gate(
                candidate_properties(
                    context=dg.build_asset_context(),
                    search_criteria=SearchCriteriaResource(
                        min_budget=400_000, max_budget=600_000
                    ),
                    cache=CacheResource(data_dir=str(tmp_path)),
                    isochrone_intersection=[_AREA],
                )
            )[0]
            for _ in range(2)
        ]

    assert runs == [[from_rightmove_map(kept)]] * 2
    assert {
        (call.kwargs["min_price"], call.kwargs["max_price"])
        for call in fetch.await_args_list
    } == {(400_000, 600_000)}
    with sqlite3.connect(tmp_path / "property_locations_cache.db") as conn:
        tiles = [row[0] for row in conn.execute("SELECT item FROM cache")]
    assert len(tiles) == fetch.await_count > 0
    map_results = pydantic.TypeAdapter(list[rightmove.models.MapProperty])
    assert all(map_results.validate_json(t) == [kept, rejected] for t in tiles)
