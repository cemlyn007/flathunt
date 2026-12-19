"""Tests for the array-backed transport graph.

The fixtures build a deliberately small network so that reachability, component
splitting and intersection can be reasoned about by hand:

    road_a(0) --1min-- road_a2(1)          road_b(4)
        |                                      |
       1min                                   1min
        |                                      |
    station_1(2) ------- 5min transit ---- station_2(3)

The two road areas are joined *only* through the transit link, which lets us assert
that station-to-station edges are excluded when splitting into walkable regions.
"""

import numpy as np
import shapely

from flathunt.commute.geometry import wgs84_to_bng
from flathunt.commute.graph import (
    GraphIndex,
    build_graph,
    intersect,
    isochrone,
    isochrone_from_node,
    make_poly,
)

ORIGIN_LON, ORIGIN_LAT = -0.1276, 51.5074
BOUNDS = (0.0, 0.0, 0.0, 0.0)

ROAD_A, ROAD_A2, STATION_1, STATION_2, ROAD_B = range(5)


def build_two_island_graph():
    """Two walkable islands joined only by a station-to-station transit edge."""
    east, north = wgs84_to_bng(ORIGIN_LON, ORIGIN_LAT)
    xy = np.array(
        [
            [east, north],  # ROAD_A
            [east + 100, north],  # ROAD_A2
            [east + 50, north + 50],  # STATION_1
            [east + 10_000, north],  # STATION_2
            [east + 10_100, north],  # ROAD_B
        ],
        dtype=np.float64,
    )
    return build_graph(
        xy=xy,
        u=np.array([ROAD_A, ROAD_A, STATION_1, STATION_2], dtype=np.int32),
        v=np.array([ROAD_A2, STATION_1, STATION_2, ROAD_B], dtype=np.int32),
        durations=np.array([1.0, 1.0, 5.0, 1.0], dtype=np.float64),
        is_station=np.array([False, False, True, True, False]),
        wgs84_bounds=BOUNDS,
    )


def simple_graph(u, v, durations, num_nodes=4):
    """A graph of ``num_nodes`` road nodes spaced 100m apart on a line."""
    return build_graph(
        xy=np.column_stack([
            np.arange(num_nodes, dtype=np.float64) * 100.0,
            np.zeros(num_nodes),
        ]),
        u=np.array(u, dtype=np.int32),
        v=np.array(v, dtype=np.int32),
        durations=np.array(durations, dtype=np.float64),
        is_station=np.zeros(num_nodes, dtype=bool),
        wgs84_bounds=BOUNDS,
    )


class TestBuildGraph:
    def test_drops_self_loops(self):
        graph = simple_graph(u=[0, 1], v=[0, 2], durations=[1.0, 1.0])
        assert graph.num_edges == 1
        assert graph.edges.tolist() == [[1, 2]]

    def test_canonicalises_endpoints_so_u_is_less_than_v(self):
        graph = simple_graph(u=[3], v=[1], durations=[1.0])
        assert graph.edges.tolist() == [[1, 3]]

    def test_collapses_duplicate_edges_keeping_the_last_duration(self):
        # Matches networkx add_edge, which overwrites an existing edge's attributes.
        graph = simple_graph(u=[0, 1], v=[1, 0], durations=[9.0, 2.0])
        assert graph.num_edges == 1
        assert graph.durations.tolist() == [2.0]

    def test_zero_duration_edge_survives(self):
        # scipy.sparse.csgraph treats a stored 0.0 as "no edge", so it must be clamped.
        graph = simple_graph(u=[0], v=[1], durations=[0.0])
        index = GraphIndex(graph)
        assert index.reachable(0, max_duration=0.5)[1]


class TestReachability:
    def test_respects_the_duration_budget(self):
        graph = simple_graph(u=[0, 1, 2], v=[1, 2, 3], durations=[1.0, 1.0, 50.0])
        reachable = GraphIndex(graph).reachable(0, max_duration=2.0)
        assert reachable.tolist() == [True, True, True, False]

    def test_unreachable_nodes_are_excluded(self):
        graph = simple_graph(u=[0], v=[1], durations=[1.0])
        reachable = GraphIndex(graph).reachable(0, max_duration=1000.0)
        assert reachable.tolist() == [True, True, False, False]

    def test_station_cost_penalises_edges_touching_a_station(self):
        graph = build_two_island_graph()
        # ROAD_A -> STATION_1 costs 1 minute; a 10 minute penalty puts it out of budget.
        assert GraphIndex(graph, station_cost=0.0).reachable(ROAD_A, 2.0)[STATION_1]
        assert not GraphIndex(graph, station_cost=10.0).reachable(ROAD_A, 2.0)[
            STATION_1
        ]


class TestIsochrone:
    def test_splits_into_walkable_regions_across_a_transit_link(self):
        graph = build_two_island_graph()
        index = GraphIndex(graph)

        regions = isochrone(index, ORIGIN_LON, ORIGIN_LAT, max_duration=100.0)

        # Everything is reachable, but dropping the station-to-station edge leaves two
        # disconnected walkable islands rather than one region spanning the transit link.
        assert len(regions) == 2
        assert {tuple(r.nodes.tolist()) for r in regions} == {
            (ROAD_A, ROAD_A2, STATION_1),
            (STATION_2, ROAD_B),
        }

    def test_excludes_the_station_to_station_edge(self):
        graph = build_two_island_graph()
        regions = isochrone(
            GraphIndex(graph), ORIGIN_LON, ORIGIN_LAT, max_duration=100.0
        )
        edges = np.concatenate([r.edges for r in regions])
        endpoints = graph.edges[edges]
        both_stations = (
            graph.is_station[endpoints[:, 0]] & graph.is_station[endpoints[:, 1]]
        )
        assert not both_stations.any()

    def test_starts_from_a_road_node_never_a_station(self):
        graph = build_two_island_graph()
        source = GraphIndex(graph).nearest_road_node(ORIGIN_LON, ORIGIN_LAT)
        assert not graph.is_station[source]

    def test_budget_limits_the_region(self):
        graph = build_two_island_graph()
        regions = isochrone(GraphIndex(graph), ORIGIN_LON, ORIGIN_LAT, max_duration=0.5)
        assert [r.nodes.tolist() for r in regions] == [[ROAD_A]]


class TestIntersect:
    def test_returns_the_region_common_to_every_isochrone(self):
        graph = simple_graph(u=[0, 1, 2], v=[1, 2, 3], durations=[1.0, 1.0, 1.0])
        index = GraphIndex(graph)
        # From node 0 within 2 min: {0,1,2}. From node 3 within 2 min: {1,2,3}.
        from_start = isochrone_from_node(index, 0, max_duration=2.0)
        from_end = isochrone_from_node(index, 3, max_duration=2.0)

        common = intersect(graph, [from_start, from_end])

        assert len(common) == 1
        assert common[0].nodes.tolist() == [1, 2]

    def test_disjoint_isochrones_intersect_to_nothing(self):
        graph = simple_graph(u=[0, 1, 2], v=[1, 2, 3], durations=[1.0, 50.0, 1.0])
        index = GraphIndex(graph)
        from_start = isochrone_from_node(index, 0, max_duration=2.0)
        from_end = isochrone_from_node(index, 3, max_duration=2.0)

        assert intersect(graph, [from_start, from_end]) == []

    def test_no_groups_intersects_to_nothing(self):
        assert intersect(simple_graph(u=[0], v=[1], durations=[1.0]), []) == []


class TestMakePoly:
    def test_reconstructs_the_edge_geometry_from_its_endpoints(self):
        # Edge geometry is not stored; this is what lets us drop it.
        graph = simple_graph(u=[0], v=[1], durations=[1.0])
        (region,) = isochrone_from_node(GraphIndex(graph), 0, max_duration=1.0)

        poly = make_poly(graph, region, edge_buff=25, node_buff=0)

        expected = shapely.LineString([graph.xy[0], graph.xy[1]]).buffer(25)
        assert poly.equals(expected)
