"""Tests for coordinate conversions between WGS84 and British National Grid."""

from itertools import starmap

import numpy as np
import pytest
import shapely

from flathunt.commute.geometry import (
    poly_bng_to_wgs84,
    poly_bng_to_wgs84_coords,
    wgs84_to_bng,
    wgs84_to_bng_array,
)

# Trafalgar Square, which sits at roughly 530000 E, 180400 N on the national grid.
# The reference is approximate, so this only guards against gross errors such as
# swapped axes or the wrong projection.
_LON, _LAT = -0.1281, 51.5080
_EASTING, _NORTHING = 530000, 180400


def test_wgs84_to_bng_lands_near_known_location() -> None:
    easting, northing = wgs84_to_bng(_LON, _LAT)

    assert easting == pytest.approx(_EASTING, abs=50)
    assert northing == pytest.approx(_NORTHING, abs=50)


def test_array_conversion_matches_point_conversion() -> None:
    lons, lats = [_LON, -0.2, 0.1], [_LAT, 51.4, 51.6]

    result = wgs84_to_bng_array(lons, lats)

    assert result.shape == (3, 2)
    expected = list(starmap(wgs84_to_bng, zip(lons, lats, strict=True)))
    np.testing.assert_allclose(result, expected)


def test_polygon_round_trips_through_wgs84_with_holes_intact() -> None:
    centre = shapely.Point(_EASTING, _NORTHING)
    poly = centre.buffer(500).difference(centre.buffer(100))

    converted = poly_bng_to_wgs84(poly)

    assert isinstance(converted, shapely.Polygon)
    assert len(converted.interiors) == 1
    assert converted.centroid.x == pytest.approx(_LON, abs=1e-3)
    assert converted.centroid.y == pytest.approx(_LAT, abs=1e-3)


def test_exterior_coords_are_lat_lon_in_ring_order() -> None:
    poly = shapely.box(_EASTING, _NORTHING, _EASTING + 100, _NORTHING + 100)

    coords = poly_bng_to_wgs84_coords(poly)

    expected = shapely.get_coordinates(poly_bng_to_wgs84(poly).exterior)
    assert coords[0] == coords[-1]
    np.testing.assert_allclose([(c.lon, c.lat) for c in coords], expected)
