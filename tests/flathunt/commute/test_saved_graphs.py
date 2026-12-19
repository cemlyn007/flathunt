"""Graphs saved before ``TransportGraph`` moved must still load.

The live deployment rebuilds its graphs only when the road or TfL source data
changes, so it reads the old pickles long after a deploy.
"""

import pickle
from pathlib import Path

import numpy as np
import pytest

from flathunt.commute import isochrone
from flathunt.commute.graph import TransportGraph, build_graph


@pytest.fixture
def old_pickle(monkeypatch: pytest.MonkeyPatch) -> bytes:
    """Return a saved graph that names the class's old import path."""
    graph = build_graph(
        xy=np.array([[0.0, 0.0], [100.0, 0.0]]),
        u=np.array([0], dtype=np.int32),
        v=np.array([1], dtype=np.int32),
        durations=np.array([1.5]),
        is_station=np.array([False, False]),
        wgs84_bounds=(-0.1, 51.0, 0.1, 52.0),
    )
    with monkeypatch.context() as patched:
        patched.setattr(TransportGraph, "__module__", "flathunt.graph")
        data = pickle.dumps(graph)
    assert b"flathunt.graph" in data
    assert b"flathunt.commute.graph" not in data
    return data


def test_a_graph_saved_under_the_old_path_loads(old_pickle: bytes) -> None:
    graph = pickle.loads(old_pickle)

    assert type(graph) is TransportGraph
    assert graph.durations.tolist() == [1.5]


def test_the_dashboard_loads_a_graph_saved_under_the_old_path(
    old_pickle: bytes, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "roads_and_transport"
    path.write_bytes(old_pickle)
    monkeypatch.setattr(isochrone, "GRAPH_PATH", path)

    assert isochrone.load_graph(0).graph.num_edges == 1
