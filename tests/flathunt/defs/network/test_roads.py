"""Tests for building the road graph from raw geometries."""

from itertools import starmap

import numpy as np
import pytest
import shapely

from flathunt.commute.geometry import WGS84, wgs84_to_bng
from flathunt.defs.network.roads import create_roads_graph


def _roads() -> np.ndarray:
    # Two roads sharing the vertex (-0.10, 51.50).
    return np.array(
        [
            shapely.LineString([(-0.11, 51.50), (-0.10, 51.50), (-0.09, 51.50)]),
            shapely.LineString([(-0.10, 51.50), (-0.10, 51.51)]),
        ],
        dtype=object,
    )


def test_shared_vertices_collapse_into_one_node() -> None:
    graph = create_roads_graph(_roads(), WGS84, meters_per_minute=60)

    assert graph.num_nodes == 4
    assert graph.num_edges == 3
    assert not graph.is_station.any()


def test_nodes_are_projected_to_bng() -> None:
    graph = create_roads_graph(_roads(), WGS84, meters_per_minute=60)

    expected = sorted(
        starmap(
            wgs84_to_bng, [(-0.11, 51.5), (-0.1, 51.5), (-0.09, 51.5), (-0.1, 51.51)]
        )
    )
    assert sorted(map(tuple, graph.xy.tolist())) == [
        pytest.approx(node) for node in expected
    ]


def test_durations_are_edge_length_over_walking_speed() -> None:
    graph = create_roads_graph(_roads(), WGS84, meters_per_minute=60)

    u, v = graph.edges[:, 0], graph.edges[:, 1]
    lengths = np.hypot(*(graph.xy[u] - graph.xy[v]).T)
    np.testing.assert_allclose(graph.durations, lengths / 60)


def test_bounds_stay_in_source_coordinates() -> None:
    graph = create_roads_graph(_roads(), WGS84, meters_per_minute=60)

    assert graph.wgs84_bounds == pytest.approx((-0.11, 51.50, -0.09, 51.51))


def test_rejects_non_linestring_geometry() -> None:
    geometries = np.array([shapely.Point(-0.1, 51.5)], dtype=object)

    with pytest.raises(ValueError, match="LineString"):
        create_roads_graph(geometries, WGS84, meters_per_minute=60)
