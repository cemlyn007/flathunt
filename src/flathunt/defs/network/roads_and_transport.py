import dagster as dg
import numpy as np
from scipy.spatial import KDTree

from flathunt.commute.graph import TransportGraph, build_graph


class Config(dg.Config):
    meters_per_minute: float = 60


def compose(
    roads: TransportGraph, transport: TransportGraph, meters_per_minute: float
) -> TransportGraph:
    """Merge the road and transit networks and link each station to the street network.

    Nodes sharing a coordinate are collapsed into one. Every station is then joined to
    its nearest road node by a walking edge, so a journey can transfer between the two
    networks.

    Args:
        roads: The road network.
        transport: The transit network, whose nodes are all stations.
        meters_per_minute: Walking speed used to cost the station-to-road links.

    Returns:
        The merged :class:`TransportGraph`.
    """
    xy, inverse = np.unique(
        np.vstack([roads.xy, transport.xy]), axis=0, return_inverse=True
    )
    inverse = inverse.ravel()
    road_node = inverse[: roads.num_nodes]
    transport_node = inverse[roads.num_nodes :]

    is_station = np.zeros(len(xy), dtype=bool)
    is_station[transport_node] = True

    station_nodes = np.flatnonzero(is_station).astype(np.int32)
    road_nodes = np.flatnonzero(~is_station).astype(np.int32)
    walk_metres, nearest = KDTree(xy[road_nodes]).query(xy[station_nodes])

    return build_graph(
        xy=xy,
        u=np.concatenate([
            road_node[roads.edges[:, 0]],
            transport_node[transport.edges[:, 0]],
            station_nodes,
        ]).astype(np.int32),
        v=np.concatenate([
            road_node[roads.edges[:, 1]],
            transport_node[transport.edges[:, 1]],
            road_nodes[nearest],
        ]).astype(np.int32),
        durations=np.concatenate([
            roads.durations,
            transport.durations,
            walk_metres / meters_per_minute,
        ]),
        is_station=is_station,
        wgs84_bounds=(
            min(roads.wgs84_bounds[0], transport.wgs84_bounds[0]),
            min(roads.wgs84_bounds[1], transport.wgs84_bounds[1]),
            max(roads.wgs84_bounds[2], transport.wgs84_bounds[2]),
            max(roads.wgs84_bounds[3], transport.wgs84_bounds[3]),
        ),
    )


@dg.asset(
    automation_condition=dg.AutomationCondition.eager(), group_name="network_data"
)
def roads_and_transport(
    context: dg.AssetExecutionContext,
    config: Config,
    roads: TransportGraph,
    transport: TransportGraph,
) -> TransportGraph:
    """Merge road and transport graphs, connecting transport nodes to nearby road nodes.

    Args:
        config: Asset configuration with meters_per_minute conversion factor.
        roads: The road network.
        transport: The public transit network.

    Returns:
        A merged graph with both road and transport connectivity.
    """
    graph = compose(roads, transport, config.meters_per_minute)
    context.add_output_metadata({
        "node_count": graph.num_nodes,
        "edge_count": graph.num_edges,
        "station_count": int(graph.is_station.sum()),
    })
    return graph
