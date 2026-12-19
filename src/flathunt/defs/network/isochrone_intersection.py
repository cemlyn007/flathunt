import concurrent.futures
import logging
from typing import cast

import dagster as dg
from shapely.geometry.polygon import Polygon

from flathunt.commute.graph import (
    GraphIndex,
    TransportGraph,
    intersect,
    isochrone,
    make_poly,
)
from flathunt.commute.isochrone import EDGE_BUFFER, NODE_BUFFER
from flathunt.defs.resources import QueriesResource

logger = logging.getLogger(__name__)


class Config(dg.Config):
    station_cost_offset: float = 0.0


@dg.asset(group_name="network_data", io_manager_key="fs_io_manager")
def isochrone_intersection(
    context: dg.AssetExecutionContext,
    config: Config,
    queries: QueriesResource,
    roads_and_transport: TransportGraph,
) -> list[Polygon]:
    """Compute the isochrone intersection polygons for a set of commute destinations.

    For each query destination the reachable area within its ``max_duration``
    is computed as a set of subgraphs.  Those sets are then intersected to find
    the region that is reachable from *every* destination within its respective
    time limit.  The resulting connected components are converted to Shapely
    Polygons in British National Grid (EPSG:27700).

    Args:
        config: Asset configuration containing an optional station penalty.
        queries: The configured commute destinations.
        roads_and_transport: The merged road + transit graph.

    Returns:
        A list of non-empty BNG Polygons representing the intersection area.
        Returns an empty list when no intersection exists.
    """
    if not queries.queries:
        logger.warning("No commute queries configured; returning empty intersection.")
        return []

    index = GraphIndex(roads_and_transport, config.station_cost_offset)

    logger.info("Computing isochrones for %d queries.", len(queries.queries))
    isochrone_subgraphs = [
        isochrone(index, q.lon, q.lat, q.max_duration) for q in queries.queries
    ]

    logger.info("Computing intersection of isochrone subgraphs.")
    intersection_subgraphs = intersect(roads_and_transport, isochrone_subgraphs)

    if not intersection_subgraphs:
        logger.warning("Isochrone intersection is empty.")
        return []

    logger.info(
        "Building polygons from %d intersection subgraph(s).",
        len(intersection_subgraphs),
    )
    # Buffering and unioning happen inside GEOS, which releases the GIL, so threads
    # genuinely parallelise here -- this is the slowest step of the asset.
    with concurrent.futures.ThreadPoolExecutor() as executor:
        polys = list(
            executor.map(
                lambda subgraph: make_poly(
                    roads_and_transport, subgraph, EDGE_BUFFER, NODE_BUFFER
                ),
                intersection_subgraphs,
            )
        )

    non_empty = cast(list[Polygon], [p for p in polys if not p.is_empty])
    logger.info("Produced %d non-empty intersection polygon(s).", len(non_empty))
    context.add_output_metadata({"polygon_count": len(non_empty)})
    return non_empty
