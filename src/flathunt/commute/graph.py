"""Array-backed transport graph.

The road-and-transport network is stored as a handful of NumPy arrays rather than
a ``networkx.Graph``.  Nodes are identified by their integer index into ``xy``,
which makes set operations on subgraphs (intersection in particular) plain boolean
mask arithmetic, and lets ``scipy.sparse.csgraph`` do the traversal in C.

Edge geometry is deliberately *not* stored: every edge is a straight line between
its two endpoints, so it is reconstructed on demand from ``xy`` in :func:`make_poly`.
"""

import dataclasses

import numpy as np
import numpy.typing as npt
import shapely
from scipy.sparse import coo_matrix, csr_matrix
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import KDTree

from flathunt.commute.geometry import wgs84_to_bng

# scipy.sparse.csgraph reads a stored 0.0 as "no edge", so zero-duration edges would
# silently vanish from the network.  Durations are clamped to this instead.
_MIN_DURATION = 1e-6

# shapely.buffer defaults to 8 segments per quadrant, but GeoSeries.buffer -- which this
# replaced -- defaults to 16.  Kept at 16 so polygons come out identical to before.
_QUAD_SEGS = 16

Bounds = tuple[float, float, float, float]


@dataclasses.dataclass(frozen=True)
class TransportGraph:
    """A road-and-transit network held as flat arrays.

    Attributes:
        xy: ``(N, 2)`` node coordinates in British National Grid metres.
        edges: ``(M, 2)`` node index pairs, canonicalised so ``u < v``.
        durations: ``(M,)`` edge traversal times in minutes.
        is_station: ``(N,)`` mask marking transit station nodes.
        wgs84_bounds: ``(min_lon, min_lat, max_lon, max_lat)`` of the network.
    """

    xy: npt.NDArray[np.float64]
    edges: npt.NDArray[np.int32]
    durations: npt.NDArray[np.float64]
    is_station: npt.NDArray[np.bool_]
    wgs84_bounds: Bounds

    @property
    def num_nodes(self) -> int:
        """Number of nodes in the graph."""
        return int(self.xy.shape[0])

    @property
    def num_edges(self) -> int:
        """Number of undirected edges in the graph."""
        return int(self.edges.shape[0])


@dataclasses.dataclass(frozen=True)
class SubGraph:
    """A connected region of a :class:`TransportGraph`.

    Attributes:
        nodes: Node indices into the parent graph's ``xy``.
        edges: Edge indices into the parent graph's ``edges``.
    """

    nodes: npt.NDArray[np.int32]
    edges: npt.NDArray[np.int32]


def build_graph(
    xy: npt.NDArray[np.float64],
    u: npt.NDArray[np.int32],
    v: npt.NDArray[np.int32],
    durations: npt.NDArray[np.float64],
    is_station: npt.NDArray[np.bool_],
    wgs84_bounds: Bounds,
) -> TransportGraph:
    """Assemble a graph, dropping self-loops and collapsing duplicate edges.

    Where an edge is supplied more than once the last duration wins, matching
    ``networkx.Graph.add_edge``, which overwrites the attributes of an existing edge.

    Args:
        xy: ``(N, 2)`` node coordinates in BNG metres.
        u: ``(M,)`` source node indices.
        v: ``(M,)`` target node indices.
        durations: ``(M,)`` edge traversal times in minutes.
        is_station: ``(N,)`` mask marking transit station nodes.
        wgs84_bounds: ``(min_lon, min_lat, max_lon, max_lat)`` of the network.

    Returns:
        The assembled :class:`TransportGraph`.
    """
    keep = u != v
    u, v = u[keep], v[keep]
    durations = durations[keep]

    lo = np.minimum(u, v).astype(np.int64)
    hi = np.maximum(u, v).astype(np.int64)
    key = lo * len(xy) + hi

    # np.unique keeps the first occurrence of each key, so reverse to keep the last.
    _, first_of_reversed = np.unique(key[::-1], return_index=True)
    last = len(key) - 1 - first_of_reversed

    return TransportGraph(
        xy=xy,
        edges=np.column_stack([lo[last], hi[last]]).astype(np.int32),
        durations=np.maximum(durations[last], _MIN_DURATION),
        is_station=is_station,
        wgs84_bounds=wgs84_bounds,
    )


class GraphIndex:
    """Query-ready view over a :class:`TransportGraph`.

    Builds the adjacency matrix and the road-node KD-tree once so that repeated
    isochrone lookups against the same network do not pay for them again.
    """

    def __init__(self, graph: TransportGraph, station_cost: float = 0.0) -> None:
        """Index a graph, optionally penalising travel through stations.

        Args:
            graph: The network to index.
            station_cost: Minutes added to every edge touching a station node.
        """
        self.graph = graph
        u, v = graph.edges[:, 0], graph.edges[:, 1]

        durations = graph.durations
        if station_cost:
            touches_station = graph.is_station[u] | graph.is_station[v]
            durations = np.maximum(
                durations + touches_station * station_cost, _MIN_DURATION
            )

        n = graph.num_nodes
        self.adjacency: csr_matrix = coo_matrix(
            (
                np.concatenate([durations, durations]),
                (np.concatenate([u, v]), np.concatenate([v, u])),
            ),
            shape=(n, n),
        ).tocsr()

        self.road_nodes = np.flatnonzero(~graph.is_station).astype(np.int32)
        self._road_tree = KDTree(graph.xy[self.road_nodes])

    def nearest_road_node(self, lon: float, lat: float) -> int:
        """Return the index of the road node closest to a WGS84 coordinate.

        Stations are excluded so that a journey always begins on the street network.

        Args:
            lon: Longitude in WGS84.
            lat: Latitude in WGS84.

        Returns:
            A node index into the parent graph's ``xy``.
        """
        _, i = self._road_tree.query([wgs84_to_bng(lon, lat)])
        return int(self.road_nodes[int(i[0])])

    def reachable(self, source: int, max_duration: float) -> npt.NDArray[np.bool_]:
        """Return a mask of nodes reachable from ``source`` within ``max_duration``.

        Args:
            source: Index of the origin node.
            max_duration: Travel time budget in minutes.

        Returns:
            An ``(N,)`` boolean mask over the parent graph's nodes.
        """
        distances = dijkstra(
            self.adjacency,
            directed=False,
            indices=source,
            limit=max_duration,
            min_only=True,
        )
        return np.isfinite(distances)


def _split_by_label(
    values: npt.NDArray[np.int32], labels: npt.NDArray[np.intp], num_labels: int
) -> list[npt.NDArray[np.int32]]:
    """Group ``values`` into one array per label, ordered by label."""
    order = np.argsort(labels, kind="stable")
    starts = np.searchsorted(labels[order], np.arange(num_labels))
    return np.split(values[order], starts[1:])


def _components(
    graph: TransportGraph,
    node_mask: npt.NDArray[np.bool_],
    edge_mask: npt.NDArray[np.bool_],
) -> list[SubGraph]:
    """Split the region selected by the masks into connected subgraphs."""
    nodes = np.flatnonzero(node_mask).astype(np.int32)
    if nodes.size == 0:
        return []
    edges = np.flatnonzero(edge_mask).astype(np.int32)

    local = np.full(graph.num_nodes, -1, dtype=np.int32)
    local[nodes] = np.arange(nodes.size, dtype=np.int32)
    u = local[graph.edges[edges, 0]]
    v = local[graph.edges[edges, 1]]

    adjacency = coo_matrix(
        (np.ones(edges.size, dtype=np.int8), (u, v)),
        shape=(nodes.size, nodes.size),
    )
    num_labels, labels = connected_components(adjacency, directed=False)

    node_groups = _split_by_label(nodes, labels, num_labels)
    edge_groups = _split_by_label(edges, labels[u], num_labels)
    return [
        SubGraph(nodes=n, edges=e)
        for n, e in zip(node_groups, edge_groups, strict=True)
    ]


def _walkable_edges(graph: TransportGraph) -> npt.NDArray[np.bool_]:
    """Mask out station-to-station edges so transit corridors stay out of polygons."""
    u, v = graph.edges[:, 0], graph.edges[:, 1]
    return ~(graph.is_station[u] & graph.is_station[v])


def isochrone_from_node(
    index: GraphIndex, source: int, max_duration: float
) -> list[SubGraph]:
    """Find the regions reachable from a node within a travel-time budget.

    Station-to-station edges are dropped before splitting into components, so each
    subgraph is a contiguous area reachable on foot rather than a transit corridor.

    Args:
        index: The indexed network to search.
        source: Index of the origin node.
        max_duration: Travel time budget in minutes.

    Returns:
        One :class:`SubGraph` per connected reachable region.
    """
    graph = index.graph
    node_mask = index.reachable(source, max_duration)
    edge_mask = (
        node_mask[graph.edges[:, 0]]
        & node_mask[graph.edges[:, 1]]
        & _walkable_edges(graph)
    )
    return _components(graph, node_mask, edge_mask)


def isochrone(
    index: GraphIndex, lon: float, lat: float, max_duration: float
) -> list[SubGraph]:
    """Find the regions reachable from a coordinate within a travel-time budget.

    Args:
        index: The indexed network to search.
        lon: Origin longitude in WGS84.
        lat: Origin latitude in WGS84.
        max_duration: Travel time budget in minutes.

    Returns:
        One :class:`SubGraph` per connected reachable region.
    """
    return isochrone_from_node(index, index.nearest_road_node(lon, lat), max_duration)


def intersect(graph: TransportGraph, groups: list[list[SubGraph]]) -> list[SubGraph]:
    """Intersect several isochrones, returning the regions common to all of them.

    Args:
        graph: The parent network the subgraphs index into.
        groups: One list of subgraphs per query location.

    Returns:
        The connected regions reachable from *every* query location.
    """
    if not groups:
        return []

    node_mask = np.ones(graph.num_nodes, dtype=bool)
    edge_mask = np.ones(graph.num_edges, dtype=bool)
    for group in groups:
        group_nodes = np.zeros(graph.num_nodes, dtype=bool)
        group_edges = np.zeros(graph.num_edges, dtype=bool)
        for subgraph in group:
            group_nodes[subgraph.nodes] = True
            group_edges[subgraph.edges] = True
        node_mask &= group_nodes
        edge_mask &= group_edges

    return _components(graph, node_mask, edge_mask)


def make_poly(
    graph: TransportGraph, subgraph: SubGraph, edge_buff: float, node_buff: float
) -> shapely.Geometry:
    """Buffer a subgraph's nodes and edges into a single covering polygon.

    Args:
        graph: The parent network the subgraph indexes into.
        subgraph: The region to cover.
        edge_buff: Buffer radius in metres applied to each edge.
        node_buff: Buffer radius in metres applied to each node.

    Returns:
        The union of the buffered nodes and edges, in BNG metres.
    """
    u = graph.edges[subgraph.edges, 0]
    v = graph.edges[subgraph.edges, 1]

    coords = np.empty((u.size * 2, 2), dtype=np.float64)
    coords[0::2] = graph.xy[u]
    coords[1::2] = graph.xy[v]
    lines = shapely.linestrings(coords, indices=np.repeat(np.arange(u.size), 2))

    points = shapely.points(graph.xy[subgraph.nodes])
    return shapely.union_all(
        np.concatenate([
            shapely.buffer(points, node_buff, quad_segs=_QUAD_SEGS),
            shapely.buffer(lines, edge_buff, quad_segs=_QUAD_SEGS),
        ])
    )
