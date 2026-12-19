"""The dashboard's own filters."""

import pytest

import rightmove.models
from flathunt.commute.coords import CommuteDest
from flathunt.ui.filters import (
    filter_by_commute,
    filter_properties_by_budget_and_features,
)
from tests.rightmove.payloads import make_property

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _map_property(
    *,
    id: int = 1,
    display_size: str | None = None,
    property_url: str | None = "http://rightmove.co.uk/properties/1",
) -> rightmove.models.MapProperty:
    return rightmove.models.MapProperty.model_construct(
        id=id,
        display_size=display_size,
        display_address="1 Test Street",
        location=rightmove.models.Location.model_construct(
            latitude=51.5, longitude=-0.1
        ),
        price=rightmove.models.Price.model_construct(
            amount=400_000, frequency="monthly"
        ),
        number_of_images=1,
        number_of_floorplans=1,
        bedrooms=None,
        bathrooms=None,
        property_url=property_url,
    )


def _dest(max_duration: float = 60.0) -> CommuteDest:
    return CommuteDest(lon=-0.1, lat=51.5, max_duration=max_duration)


# ---------------------------------------------------------------------------
# filter_by_commute
# ---------------------------------------------------------------------------


class TestFilterByCommute:
    def test_filter_by_commute_keeps_unknown_duration(self):
        """A property with a None (unknown) commute duration must be KEPT."""
        prop = _map_property(id=1)
        dest = _dest(max_duration=60.0)
        # One destination, duration unknown (None)
        result = filter_by_commute([prop], [[None]], [dest])
        assert len(result) == 1
        assert result[0][0] is prop

    def test_filter_by_commute_rejects_known_over_limit(self):
        """A property with a known duration above the destination max is REJECTED."""
        prop = _map_property(id=1)
        dest = _dest(max_duration=30.0)
        result = filter_by_commute([prop], [[45]], [dest])
        assert result == []

    def test_filter_by_commute_keeps_within_limit(self):
        """A property with all known durations within limits is KEPT."""
        prop = _map_property(id=1)
        dest = _dest(max_duration=60.0)
        result = filter_by_commute([prop], [[30]], [dest])
        assert len(result) == 1
        assert result[0][0] is prop

    def test_filter_by_commute_mixed_unknown_and_known_within_limit(self):
        """Multiple destinations: None for one, known+ok for another → KEPT."""
        prop = _map_property(id=1)
        dest1 = _dest(max_duration=60.0)
        dest2 = _dest(max_duration=45.0)
        result = filter_by_commute([prop], [[None, 30]], [dest1, dest2])
        assert len(result) == 1

    def test_filter_by_commute_mixed_unknown_and_known_over_limit(self):
        """Multiple destinations: None for one, known+exceeded for another → REJECTED."""
        prop = _map_property(id=1)
        dest1 = _dest(max_duration=60.0)
        dest2 = _dest(max_duration=45.0)
        result = filter_by_commute([prop], [[None, 90]], [dest1, dest2])
        assert result == []

    def test_filter_by_commute_returns_durations_alongside_property(self):
        """Return shape is (property, durations) pairs."""
        prop = _map_property(id=1)
        dest = _dest(max_duration=60.0)
        durations = [30]
        result = filter_by_commute([prop], [durations], [dest])
        assert result[0] == (prop, durations)


def test_filter_by_commute_all_pass():
    props = [make_property(id=1), make_property(id=2)]
    durations = [[10, 15], [20, 25]]
    queries = [CommuteDest(-0.1, 51.5, 30), CommuteDest(-0.2, 51.6, 30)]
    result = filter_by_commute(props, durations, queries)
    assert [p for p, _ in result] == props


def test_filter_by_commute_excludes_over_limit():
    prop_ok = make_property(id=1)
    prop_slow = make_property(id=2)
    durations = [[10, 15], [10, 35]]  # prop_slow exceeds second query limit of 30
    queries = [CommuteDest(-0.1, 51.5, 30), CommuteDest(-0.2, 51.6, 30)]
    result = filter_by_commute([prop_ok, prop_slow], durations, queries)
    assert [p for p, _ in result] == [prop_ok]


def test_filter_by_commute_keeps_none_duration():
    """A None (unknown) duration must not cause rejection — keep the property."""
    prop = make_property(id=1)
    durations = [[None, 15]]
    queries = [CommuteDest(-0.1, 51.5, 30), CommuteDest(-0.2, 51.6, 30)]
    result = filter_by_commute([prop], durations, queries)
    assert len(result) == 1
    assert result[0][0] is prop


def test_filter_by_commute_empty_properties():
    result = filter_by_commute([], [], [CommuteDest(-0.1, 51.5, 30)])
    assert result == []


def test_filter_by_commute_returns_durations_alongside_properties():
    prop = make_property(id=1)
    durations = [[10, 20]]
    queries = [CommuteDest(-0.1, 51.5, 30), CommuteDest(-0.2, 51.6, 30)]
    result = filter_by_commute([prop], durations, queries)
    assert len(result) == 1
    returned_prop, returned_durations = result[0]
    assert returned_prop is prop
    assert returned_durations == [10, 20]


def test_filter_by_commute_mismatched_properties_and_durations_raises():
    props = [make_property(id=1), make_property(id=2)]
    durations = [[10, 15]]  # only one entry for two properties
    queries = [CommuteDest(-0.1, 51.5, 30)]
    with pytest.raises(ValueError):
        filter_by_commute(props, durations, queries)


def test_filter_by_commute_mismatched_durations_and_queries_raises():
    prop = make_property(id=1)
    durations = [[10]]  # one duration for two queries
    queries = [CommuteDest(-0.1, 51.5, 30), CommuteDest(-0.2, 51.6, 30)]
    with pytest.raises(ValueError):
        filter_by_commute([prop], durations, queries)


def test_filter_budget_rent_in_range():
    prop = make_property(price_amount=2000, price_frequency="monthly")
    result = filter_properties_by_budget_and_features(
        [prop], 1500, 2500, False, False, 0, "RENT"
    )
    assert result == [prop]


def test_filter_budget_rent_below_min_excluded():
    prop = make_property(price_amount=1000, price_frequency="monthly")
    result = filter_properties_by_budget_and_features(
        [prop], 1500, 2500, False, False, 0, "RENT"
    )
    assert result == []


def test_filter_budget_rent_above_max_excluded():
    prop = make_property(price_amount=3000, price_frequency="monthly")
    result = filter_properties_by_budget_and_features(
        [prop], 1500, 2500, False, False, 0, "RENT"
    )
    assert result == []


def test_filter_budget_buy_uses_amount_directly():
    prop = make_property(price_amount=500000, price_frequency="monthly")
    result = filter_properties_by_budget_and_features(
        [prop], 400000, 600000, False, False, 0, "BUY"
    )
    assert result == [prop]


def test_filter_requires_floorplan_when_enabled():
    prop_with = make_property(id=1, number_of_floorplans=1)
    prop_without = make_property(id=2, number_of_floorplans=0)
    result = filter_properties_by_budget_and_features(
        [prop_with, prop_without], 0, 99999, True, False, 0, "RENT"
    )
    assert result == [prop_with]


def test_filter_floorplan_not_required_passes_both():
    prop_with = make_property(id=1, number_of_floorplans=1)
    prop_without = make_property(id=2, number_of_floorplans=0)
    result = filter_properties_by_budget_and_features(
        [prop_with, prop_without], 0, 99999, False, False, 0, "RENT"
    )
    assert result == [prop_with, prop_without]


def test_filter_requires_images_when_enabled():
    prop_with = make_property(id=1, number_of_images=3)
    prop_without = make_property(id=2, number_of_images=1)
    result = filter_properties_by_budget_and_features(
        [prop_with, prop_without], 0, 99999, False, True, 0, "RENT"
    )
    assert result == [prop_with]


def test_filter_rejects_unknown_counts_unlike_the_pipelines():
    prop = make_property().model_copy(
        update={"number_of_images": None, "number_of_floorplans": None}
    )

    def kept(*, has_floorplans: bool, has_images: bool) -> bool:
        return bool(
            filter_properties_by_budget_and_features(
                [prop], 0, 99999, has_floorplans, has_images, 0, "RENT"
            )
        )

    assert kept(has_floorplans=False, has_images=False)
    assert not kept(has_floorplans=True, has_images=False)
    assert not kept(has_floorplans=False, has_images=True)


def test_filter_excludes_property_without_url():
    prop = make_property(property_url=None)  # pyright: ignore[reportArgumentType]
    result = filter_properties_by_budget_and_features(
        [prop], 0, 99999, False, False, 0, "RENT"
    )
    assert result == []


def test_filter_size_sqm_below_minimum_excluded():
    prop = make_property(display_size="45 sqm")
    result = filter_properties_by_budget_and_features(
        [prop], 0, 99999, False, False, 50, "RENT"
    )
    assert result == []


def test_filter_size_sqm_above_minimum_passes():
    prop = make_property(display_size="60 sqm")
    result = filter_properties_by_budget_and_features(
        [prop], 0, 99999, False, False, 50, "RENT"
    )
    assert result == [prop]


def test_filter_size_sqft_converted_and_filtered():
    # 500 sq ft ≈ 46 sqm, below threshold of 50
    prop = make_property(display_size="500 sq. ft.")
    result = filter_properties_by_budget_and_features(
        [prop], 0, 99999, False, False, 50, "RENT"
    )
    assert result == []


def test_filter_no_display_size_passes():
    prop = make_property(display_size=None)
    result = filter_properties_by_budget_and_features(
        [prop], 0, 99999, False, False, 50, "RENT"
    )
    assert result == [prop]
