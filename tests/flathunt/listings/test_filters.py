"""The shared rules. ``test_listing_filter_contract`` runs them in each pipeline."""

import logging
import subprocess
import sys
from typing import Any

import pytest
from shapely.geometry import box

from flathunt.defs.resources import SearchCriteriaResource
from flathunt.listings.filters import (
    check_below_ground,
    check_delisted,
    check_floorplans,
    check_photos,
    check_price,
    check_reachable,
    check_size,
    filter_candidates,
    has_required_features,
)
from flathunt.listings.model import Listing

_CRITERIA = SearchCriteriaResource(
    min_budget=400_000, max_budget=600_000, min_square_meters=75.0
)
_ANYTHING = SearchCriteriaResource(
    min_budget=400_000,
    max_budget=600_000,
    min_square_meters=75.0,
    has_floorplans=False,
    has_images=False,
    exclude_below_ground=False,
)
# 51.5, -0.1 is at about (531979, 179607) in British National Grid.
_LONDON = box(500_000, 150_000, 560_000, 200_000)
_SCOTLAND = box(300_000, 500_000, 400_000, 600_000)


def _listing(id: int = 1, **overrides: Any) -> Listing:
    return Listing(id=id, source="zoopla", display_address="", **overrides)


def test_an_unknown_value_passes_every_check() -> None:
    listing = _listing()

    assert check_delisted(listing) is None
    assert check_price(listing, _CRITERIA) is None
    assert check_floorplans(listing, _CRITERIA) is None
    assert check_photos(listing, _CRITERIA) is None
    assert check_reachable(listing, [_LONDON]) is None
    assert check_size(listing, 75.0) is None
    assert check_below_ground(listing, _CRITERIA) is None
    assert has_required_features(listing, _CRITERIA)


@pytest.mark.parametrize(
    ("price", "passes"),
    [(399_999, False), (400_000, True), (600_000, True), (600_001, False), (0, False)],
)
def test_price(price: int, passes: bool) -> None:
    assert (check_price(_listing(price_gbp=price), _CRITERIA) is None) is passes


@pytest.mark.parametrize(("count", "passes"), [(0, False), (2, False), (3, True)])
def test_photos(count: int, passes: bool) -> None:
    listing = _listing(photo_count=count)

    assert (check_photos(listing, _CRITERIA) is None) is passes
    assert has_required_features(listing, _CRITERIA) is passes
    assert check_photos(listing, _ANYTHING) is None


@pytest.mark.parametrize(("count", "passes"), [(0, False), (1, True)])
def test_floorplans(count: int, passes: bool) -> None:
    listing = _listing(floorplan_count=count)

    assert (check_floorplans(listing, _CRITERIA) is None) is passes
    assert has_required_features(listing, _CRITERIA) is passes
    assert check_floorplans(listing, _ANYTHING) is None


@pytest.mark.parametrize(("sqm", "passes"), [(74.9, False), (75.0, True)])
def test_size(sqm: float, passes: bool) -> None:
    listing = _listing(detail_sqm=sqm)

    assert (check_size(listing, 75.0) is None) is passes
    assert has_required_features(listing, _CRITERIA) is passes


@pytest.mark.parametrize(
    ("area", "passes"),
    [
        ([_LONDON], True),
        ([_SCOTLAND, _LONDON], True),
        ([_SCOTLAND], False),
        ([], False),
    ],
    ids=["inside", "inside-one-of-two", "outside", "no-area"],
)
def test_reachable_area(area: list[Any], passes: bool) -> None:
    listing = _listing(latitude=51.5, longitude=-0.1)

    assert (check_reachable(listing, area) is None) is passes


@pytest.mark.parametrize("known", [{"latitude": 55.0}, {"longitude": -3.0}])
def test_half_a_location_is_unknown(known: dict[str, Any]) -> None:
    assert check_reachable(_listing(**known), [_LONDON]) is None


@pytest.mark.parametrize("value", [True, False])
def test_below_ground(value: bool) -> None:
    listing = _listing(is_below_ground=value)

    assert (check_below_ground(listing, _CRITERIA) is None) is not value
    assert check_below_ground(listing, _ANYTHING) is None


def test_filter_candidates_logs_why_each_listing_was_excluded(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO):
        result = filter_candidates(
            [
                _listing(1, is_delisted=True, price_gbp=1),
                _listing(2, price_gbp=700_000),
                _listing(3, price_gbp=500_000),
            ],
            _CRITERIA,
            [_LONDON],
            logging.getLogger(__name__),
        )

    assert [p.id for p in result.listings] == [3]
    assert result.counts == {
        "total_count": 3,
        "after_delisted": 2,
        "after_price": 1,
        "after_floorplans": 1,
        "after_photos": 1,
        "after_isochrone": 1,
        "after_size": 1,
        "candidate_count": 1,
    }
    assert caplog.messages[:3] == [
        "Listing 1 is confirmed delisted; excluding.",
        "Listing 2 costs £700,000, outside the budget of £400,000 to £600,000; "
        "excluding.",
        "Listing 3 kept with unknown photo count, latitude, longitude.",
    ]


def test_model_and_filters_load_no_heavy_modules() -> None:
    """The email jobs load them on every run, on a Raspberry Pi."""
    code = (
        "import sys, flathunt.listings.final, flathunt.sources.rightmove.convert,"
        " flathunt.sources.zoopla.convert;"
        "print({'dagster', 'anthropic', 'geopandas', 'pandas'} & set(sys.modules))"
    )
    loaded = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )

    assert loaded.stdout.strip() == "set()"
