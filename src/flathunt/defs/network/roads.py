import os

import dagster as dg
import numpy as np
import numpy.typing as npt
import shapely
from pyproj import Transformer

from flathunt.commute.geometry import BNG
from flathunt.commute.graph import TransportGraph, build_graph
from flathunt.defs.network.sources import roads_shapefile

_LINESTRING_TYPE_ID = 1


class Config(dg.Config):
    file_path: str = os.getenv(
        "FLATHUNT_ROADS_FILE_PATH",
        "greater-london-251126-free/gis_osm_roads_free_1.shp",
    )
    meters_per_minute: float = 60


def create_roads_graph(
    geometries: npt.NDArray[np.object_], crs: str, meters_per_minute: float
) -> TransportGraph:
    """Build a graph from road geometries with time-based edge weights.

    Each consecutive pair of vertices within a road becomes an edge, and vertices
    shared between roads collapse into a single node.

    Args:
        geometries: Road LineStrings in WGS84 longitude/latitude.
        crs: The coordinate reference system of ``geometries``, as read from the
            source file.
        meters_per_minute: Walking speed used to convert edge length to duration.

    Returns:
        A :class:`TransportGraph` of the road network, with no station nodes.

    Raises:
        ValueError: If any geometry is not a LineString, since vertices would then
            be joined across parts that are not actually connected.
    """
    if not np.all(shapely.get_type_id(geometries) == _LINESTRING_TYPE_ID):
        raise ValueError("Expected every road geometry to be a LineString")

    wgs84_bounds = shapely.total_bounds(geometries)
    lon_lat, road_index = shapely.get_coordinates(geometries, return_index=True)
    eastings, northings = Transformer.from_crs(crs, BNG, always_xy=True).transform(
        lon_lat[:, 0], lon_lat[:, 1]
    )
    coords = np.column_stack([eastings, northings])

    # Pair each vertex with its successor, except across a road boundary.
    within_road = road_index[:-1] == road_index[1:]
    starts = coords[:-1][within_road]
    ends = coords[1:][within_road]

    xy, inverse = np.unique(np.vstack([starts, ends]), axis=0, return_inverse=True)
    inverse = inverse.ravel()
    u = inverse[: len(starts)].astype(np.int32)
    v = inverse[len(starts) :].astype(np.int32)

    lengths = np.hypot(xy[u, 0] - xy[v, 0], xy[u, 1] - xy[v, 1])
    return build_graph(
        xy=xy,
        u=u,
        v=v,
        durations=lengths / meters_per_minute,
        is_station=np.zeros(len(xy), dtype=bool),
        wgs84_bounds=(
            float(wgs84_bounds[0]),
            float(wgs84_bounds[1]),
            float(wgs84_bounds[2]),
            float(wgs84_bounds[3]),
        ),
    )


@dg.asset(
    deps=[roads_shapefile],
    automation_condition=dg.AutomationCondition.eager(),
    group_name="network_data",
)
def roads(context: dg.AssetExecutionContext, config: Config) -> TransportGraph:
    # Imported here, not at module level: pyogrio imports geopandas (and so
    # pandas) whenever it is installed, and every Dagster process imports this
    # module whether or not it runs this asset. That import was the largest
    # single avoidable start-up cost of the frequent email-alert runs.
    import pyogrio.raw  # ruff: ignore[import-outside-top-level]

    # Only the geometry is needed, so the attribute table is not read at all.
    meta, _, wkb, _ = pyogrio.raw.read(config.file_path, columns=[])
    graph = create_roads_graph(
        shapely.from_wkb(wkb), meta["crs"], config.meters_per_minute
    )
    context.add_output_metadata({
        "node_count": graph.num_nodes,
        "edge_count": graph.num_edges,
    })
    return graph
