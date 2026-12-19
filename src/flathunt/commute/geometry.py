from collections.abc import Sequence

import numpy as np
import numpy.typing as npt
import shapely
from pyproj import Transformer
from shapely import Polygon

from flathunt.commute.coords import LatLon

# Coordinate system constants
WGS84 = "EPSG:4326"
BNG = "EPSG:27700"

# pyproj is used directly rather than through geopandas: these conversions run in
# the email-alert jobs, and importing geopandas (and with it pandas) costs every
# Dagster process a noticeable share of its start-up time on the Pi. geopandas'
# own to_crs builds exactly these transformers, so the results are unchanged.
_WGS84_TO_BNG = Transformer.from_crs(WGS84, BNG, always_xy=True)
_BNG_TO_WGS84 = Transformer.from_crs(BNG, WGS84, always_xy=True)


# ============================================================================
# Coordinate System Conversions
# ============================================================================


def wgs84_to_bng(lon: float, lat: float) -> tuple[float, float]:
    """Convert a WGS84 longitude/latitude point to British National Grid eastings/northings.

    Args:
        lon: Longitude in WGS84 (EPSG:4326).
        lat: Latitude in WGS84 (EPSG:4326).

    Returns:
        A tuple of (easting, northing) in BNG (EPSG:27700), in metres.
    """
    easting, northing = _WGS84_TO_BNG.transform(lon, lat)
    return float(easting), float(northing)


def wgs84_to_bng_array(
    lons: Sequence[float], lats: Sequence[float]
) -> npt.NDArray[np.float64]:
    """Convert WGS84 longitude/latitude points to British National Grid in one pass.

    Args:
        lons: Longitudes in WGS84 (EPSG:4326).
        lats: Latitudes in WGS84 (EPSG:4326).

    Returns:
        An ``(N, 2)`` array of (easting, northing) pairs in BNG (EPSG:27700), in metres.
    """
    eastings, northings = _WGS84_TO_BNG.transform(
        np.asarray(lons, dtype=np.float64), np.asarray(lats, dtype=np.float64)
    )
    return np.column_stack([eastings, northings])


# ============================================================================
# Polygon Conversions
# ============================================================================


def _bng_to_wgs84_coords(coords: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
    """Reproject an ``(N, 2)`` array of BNG coordinates to WGS84 lon/lat."""
    lons, lats = _BNG_TO_WGS84.transform(coords[:, 0], coords[:, 1])
    return np.column_stack([lons, lats])


def poly_bng_to_wgs84(poly: Polygon) -> Polygon:
    """Reproject a BNG polygon to WGS84.

    Args:
        poly: A Shapely Polygon whose coordinates are in BNG (EPSG:27700).

    Returns:
        The reprojected Polygon in WGS84 (EPSG:4326).
    """
    return shapely.transform(poly, _bng_to_wgs84_coords)


def poly_bng_to_wgs84_coords(poly: Polygon) -> list[LatLon]:
    """Convert the exterior ring of a BNG polygon to a list of WGS84 coordinates.

    Args:
        poly: A Shapely Polygon whose coordinates are in BNG (EPSG:27700).

    Returns:
        A list of ``LatLon`` coordinates in WGS84 (EPSG:4326).
    """
    xs, ys = poly.exterior.coords.xy
    lons, lats = _BNG_TO_WGS84.transform(np.asarray(xs), np.asarray(ys))
    return [
        LatLon(lat=float(lat), lon=float(lon))
        for lon, lat in zip(lons, lats, strict=True)
    ]
