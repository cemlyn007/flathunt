import asyncio
import datetime
import itertools
import logging
from collections import Counter

import dagster as dg
import numpy as np
import numpy.typing as npt
import tqdm
import tqdm.asyncio
from pydantic import Field

import tfl.api
import tfl.exceptions
import tfl.models
from flathunt.commute.geometry import wgs84_to_bng_array
from flathunt.commute.graph import Bounds, TransportGraph, build_graph
from flathunt.defs.network.sources import tfl_network_topology
from flathunt.defs.resources import TflResource

logger = logging.getLogger(__name__)


class Config(dg.Config):
    allowed_modes: list[tfl.models.ModeId] = Field(
        default_factory=lambda: [
            tfl.models.ModeId.TUBE,
            tfl.models.ModeId.OVERGROUND,
            tfl.models.ModeId.DLR,
            tfl.models.ModeId.ELIZABETH_LINE,
            tfl.models.ModeId.WALKING,
        ]
    )


def _get_next_arrival_datetime(
    allowed_modes: list[tfl.models.ModeId],
) -> datetime.datetime:
    """Get the next 09:00 UTC datetime for journey planning."""
    return tfl.api.get_next_datetime(datetime.time(9, 0, 0, tzinfo=datetime.UTC))


async def _query_journey(
    tf_client: tfl.api.Tfl,
    line_id: str,
    stop_point: tfl.models.StopPointDetail,
    other_stop_point: tfl.models.StopPointDetail,
    arrival_datetime: datetime.datetime,
    allowed_modes: list[tfl.models.ModeId],
) -> tuple[str, str, str, float | None]:
    """Query TfL for journey duration between two stops on a line.

    Args:
        tf_client: TfL API client.
        line_id: The transit line identifier.
        stop_point: Origin stop point.
        other_stop_point: Destination stop point.
        arrival_datetime: Desired arrival time for planning.
        allowed_modes: Transit modes to consider.

    Returns:
        Tuple of (line_id, from_station_id, to_station_id, duration_or_none).
    """
    try:
        journey_results = await tf_client.get_journey_results(
            from_location=stop_point.id,
            to_location=other_stop_point.id,
            arrival_datetime=arrival_datetime,
            modes=allowed_modes,
            use_multi_modal_call=False,
        )
    except tfl.exceptions.JourneyNotFoundError:
        return line_id, stop_point.id, other_stop_point.id, None
    if not isinstance(journey_results, tfl.models.JourneyResults):
        return line_id, stop_point.id, other_stop_point.id, None
    min_duration = min(jr.duration for jr in journey_results.journeys)
    return line_id, stop_point.id, other_stop_point.id, min_duration


def _locate_stop_points(
    line_id_stop_points: dict[str, list[tfl.models.StopPointDetail]],
) -> tuple[npt.NDArray[np.float64], dict[str, int], Bounds]:
    """Project every located stop point to BNG and assign it a node index.

    Stops sharing a coordinate collapse onto a single node.

    Args:
        line_id_stop_points: Mapping of line IDs to their stop points.

    Returns:
        A tuple of the ``(N, 2)`` BNG node coordinates, a mapping from NaPTAN ID to
        node index, and the WGS84 bounds of the stops.
    """
    located = {
        stop_point.naptan_id: (stop_point.lon, stop_point.lat)
        for stop_points in line_id_stop_points.values()
        for stop_point in stop_points
        if stop_point.lon is not None and stop_point.lat is not None
    }
    naptan_ids = list(located)
    lons = [located[naptan_id][0] for naptan_id in naptan_ids]
    lats = [located[naptan_id][1] for naptan_id in naptan_ids]

    projected = wgs84_to_bng_array(lons, lats)  # pyright: ignore[reportArgumentType]
    xy, inverse = np.unique(projected, axis=0, return_inverse=True)
    node_of_stop = dict(zip(naptan_ids, inverse.ravel().tolist(), strict=True))

    bounds = (min(lons), min(lats), max(lons), max(lats))
    return xy, node_of_stop, bounds


def _transport_edges(
    line_id_stop_points: dict[str, list[tfl.models.StopPointDetail]],
    all_station_durations: dict[str, dict[str, dict[str, float]]],
    node_of_stop: dict[str, int],
) -> tuple[list[int], list[int], list[float], list[tuple[str, str, str]]]:
    """Resolve every same-line stop pair to a weighted edge between station nodes.

    Args:
        line_id_stop_points: Mapping of line IDs to their stop points.
        all_station_durations: Journey durations indexed by line, from, and to station.
        node_of_stop: Mapping from NaPTAN ID to node index.

    Returns:
        A tuple of the edge source nodes, target nodes, durations in minutes, and the
        ``(line_id, from_id, to_id)`` tuples whose duration could not be resolved.
    """
    sources: list[int] = []
    targets: list[int] = []
    durations: list[float] = []
    missing_pairs: list[tuple[str, str, str]] = []

    for line_id, stop_points in line_id_stop_points.items():
        line_durations = all_station_durations.get(line_id, {})

        for stop_point, other_stop_point in itertools.combinations(stop_points, 2):
            stop_id = stop_point.naptan_id
            other_id = other_stop_point.naptan_id
            if stop_id not in node_of_stop or other_id not in node_of_stop:
                continue

            duration = line_durations.get(stop_id, {}).get(other_id)
            if duration is None:
                duration = line_durations.get(other_id, {}).get(stop_id)
            if duration is None:
                missing_pairs.append((line_id, stop_id, other_id))
                continue

            sources.append(node_of_stop[stop_id])
            targets.append(node_of_stop[other_id])
            durations.append(duration)

    return sources, targets, durations, missing_pairs


@dg.asset(
    deps=[tfl_network_topology],
    automation_condition=dg.AutomationCondition.eager(),
    group_name="network_data",
)
async def transport(
    context: dg.AssetExecutionContext, config: Config, tfl_resource: TflResource
) -> TransportGraph:
    """Build a public transit network graph from TfL data.

    Fetches current TfL line and stop point information, queries journey times
    between all stop combinations on each line, and constructs a graph with
    stations as nodes and transit connections as weighted edges.

    Args:
        config: Asset configuration with allowed transit modes.
        tfl_resource: TfL API resource providing the API key.

    Returns:
        A :class:`TransportGraph` of the TfL transit network with time-based edge
        weights. Every node is a station.
    """
    tf_client = tfl.api.Tfl(app_key=tfl_resource.api_key)
    lines = await tf_client.get_all_lines_routes()
    line_id_stop_points: dict[str, list[tfl.models.StopPointDetail]] = {}
    for line in tqdm.tqdm(lines):
        if line.mode_name not in config.allowed_modes:
            continue
        line_id_stop_points[line.id] = await tf_client.get_stop_points_by_line(line.id)

    arrival_datetime = _get_next_arrival_datetime(config.allowed_modes)
    queries = []
    for line_id, stop_points in line_id_stop_points.items():
        for stop_point, other_stop_point in itertools.combinations(stop_points, 2):
            queries.append((line_id, stop_point, other_stop_point))

    all_station_durations: dict[str, dict[str, dict[str, float]]] = {}
    awaitables = [
        _query_journey(
            tf_client,
            line_id,
            stop_point,
            other_stop_point,
            arrival_datetime,
            config.allowed_modes,
        )
        for line_id, stop_point, other_stop_point in queries
        if (
            all_station_durations
            .get(line_id, {})
            .get(stop_point.id, {})
            .get(other_stop_point.id)
            is None
        )
    ]

    for future in tqdm.asyncio.tqdm(
        asyncio.as_completed(awaitables), total=len(awaitables)
    ):
        line_id, from_station_id, to_station_id, min_duration = await future
        if min_duration is not None:
            all_station_durations.setdefault(line_id, {}).setdefault(
                from_station_id, {}
            )[to_station_id] = min_duration

    xy, node_of_stop, bounds = _locate_stop_points(line_id_stop_points)
    sources, targets, durations, missing_pairs = _transport_edges(
        line_id_stop_points, all_station_durations, node_of_stop
    )
    transport_graph = build_graph(
        xy=xy,
        u=np.asarray(sources, dtype=np.int32),
        v=np.asarray(targets, dtype=np.int32),
        durations=np.asarray(durations, dtype=np.float64),
        is_station=np.ones(len(xy), dtype=bool),
        wgs84_bounds=bounds,
    )

    logger.info("Missing pairs: %d", len(missing_pairs))
    if missing_pairs:
        line_counts = Counter(line_id for line_id, _, _ in missing_pairs)
        logger.info("Missing pairs by line:")
        for line_id, count in line_counts.most_common():
            logger.info("  %s: %d", line_id, count)
    context.add_output_metadata({
        "node_count": transport_graph.num_nodes,
        "edge_count": transport_graph.num_edges,
    })
    return transport_graph
