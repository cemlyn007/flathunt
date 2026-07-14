import os

import dagster as dg
import geopandas as gpd
import numpy as np
import shapely

from flathunt.defs.network.sources import roads_shapefile
from flathunt.geometry import BNG
from flathunt.graph import TransportGraph, build_graph

_LINESTRING_TYPE_ID = 1


class Config(dg.Config):
    file_path: str = os.getenv(
        "FLATHUNT_ROADS_FILE_PATH",
        "greater-london-251126-free/gis_osm_roads_free_1.shp",
    )
    meters_per_minute: float = 60


def create_roads_graph(
    roads_gdf: gpd.GeoDataFrame, meters_per_minute: float
) -> TransportGraph:
    """Build a graph from road geometries with time-based edge weights.

    Each consecutive pair of vertices within a road becomes an edge, and vertices
    shared between roads collapse into a single node.

    Args:
        roads_gdf: GeoDataFrame of WGS84 road LineStrings.
        meters_per_minute: Walking speed used to convert edge length to duration.

    Returns:
        A :class:`TransportGraph` of the road network, with no station nodes.

    Raises:
        ValueError: If any geometry is not a LineString, since vertices would then
            be joined across parts that are not actually connected.
    """
    wgs84_bounds = roads_gdf.total_bounds
    geometries = roads_gdf.to_crs(BNG).geometry.to_numpy()

    if not np.all(shapely.get_type_id(geometries) == _LINESTRING_TYPE_ID):
        raise ValueError("Expected every road geometry to be a LineString")

    coords, road_index = shapely.get_coordinates(geometries, return_index=True)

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
    roads_gdf = gpd.read_file(config.file_path)
    graph = create_roads_graph(roads_gdf, config.meters_per_minute)
    context.add_output_metadata({
        "node_count": graph.num_nodes,
        "edge_count": graph.num_edges,
    })
    return graph
