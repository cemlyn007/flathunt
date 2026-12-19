import pickle
from pathlib import Path

from shapely.geometry.polygon import LinearRing, Polygon

from flathunt.commute.graph import GraphIndex, TransportGraph

NODE_BUFFER = 0
EDGE_BUFFER = 25

GRAPH_PATH = Path(".dagster/storage/roads_and_transport")


def bounds_to_polygon(bounds: tuple[float, float, float, float]) -> Polygon:
    """Convert an axis-aligned bounding box to a closed rectangular Polygon.

    Args:
        bounds: A ``(min_x, min_y, max_x, max_y)`` tuple.

    Returns:
        A Shapely Polygon representing the bounding rectangle.
    """
    min_x, min_y, max_x, max_y = bounds
    return Polygon([
        (min_x, min_y),
        (min_x, max_y),
        (max_x, max_y),
        (max_x, min_y),
        (min_x, min_y),
    ])


def load_graph(station_cost: float) -> GraphIndex:
    """Load the roads-and-transport graph from Dagster storage, ready to query.

    Args:
        station_cost: Additional duration in minutes added to every edge that
            connects to at least one station node.

    Returns:
        A :class:`GraphIndex` over the combined roads-and-transport network.
    """
    graph: TransportGraph = pickle.loads(GRAPH_PATH.read_bytes())
    return GraphIndex(graph, station_cost)


def find_min_simplify_tolerance(
    exterior: LinearRing,
    max_coords: int = 1000,
    tol: float = 1e-6,
    max_iter: int = 1000,
) -> tuple[LinearRing, float]:
    """Find the smallest simplification tolerance that reduces a ring below a coordinate limit.

    Uses binary search to find the minimum Douglas-Peucker tolerance that
    brings the ring below ``max_coords`` vertices.

    Args:
        exterior: The Shapely LinearRing to simplify.
        max_coords: Maximum number of coordinates allowed. Defaults to 1000.
        tol: Convergence threshold for the binary search. Defaults to 1e-6.
        max_iter: Maximum number of binary-search iterations. Defaults to 1000.

    Returns:
        A tuple of ``(simplified_exterior, tolerance_used)``. If the ring is
        already under the limit, ``tolerance_used`` is ``0.0``.

    Raises:
        ValueError: If no tolerance up to 1e6 achieves the coordinate limit.
    """
    original_coords = len(list(exterior.coords))

    # If already under the limit, no simplification needed
    if original_coords < max_coords:
        return exterior, 0.0

    # Find an upper bound that definitely works
    # Start with a reasonable guess and double until we get under max_coords
    high = 1.0
    while len(list(exterior.simplify(high).coords)) >= max_coords:
        high *= 2
        if high > 1e6:  # Safety limit
            raise ValueError(f"Could not simplify polygon below {max_coords} coords")

    # Binary search for minimum tolerance
    low = 0.0
    simplified = exterior.simplify(high)
    if not isinstance(simplified, LinearRing):
        raise TypeError(
            f"Expected LinearRing after simplification, got {type(simplified).__name__}"
        )
    best_exterior = simplified
    best_tolerance = high

    for _ in range(max_iter):
        if high - low < tol:
            break

        mid = (low + high) / 2
        simplified = exterior.simplify(mid)
        num_coords = len(list(simplified.coords))

        if num_coords < max_coords:
            # This tolerance works, try to find a smaller one
            if not isinstance(simplified, LinearRing):
                raise TypeError(
                    f"Expected LinearRing after simplification, got {type(simplified).__name__}"
                )
            best_exterior = simplified
            best_tolerance = mid
            high = mid
        else:
            # Need more simplification (higher tolerance)
            low = mid

    return best_exterior, best_tolerance
