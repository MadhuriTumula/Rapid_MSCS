"""Snap points to the driving graph and read estimated travel times.

Travel time is the sum of edge times already stored on the Phase 2 graph.
An edge time is length divided by an OSM maxspeed or a configured fallback.
It is not a live traffic measurement, and it is not a straight-line time.
"""

import math

import geopandas as gpd
import networkx as nx
import numpy as np
import pandas as pd
from shapely.geometry import Point

from preprocessing.network import edge_speed_and_time
from utils.exceptions import ProjectError

STORAGE_CRS = "EPSG:4326"


def prepare_travel_graph(graph: nx.MultiDiGraph, fallback_speeds: dict[str, float]) -> nx.MultiDiGraph:
    """Make every edge travel time a positive float. Missing edges are recomputed."""
    for _u, _v, _key, data in graph.edges(keys=True, data=True):
        seconds = _positive_float(data.get("travel_time_seconds"))
        if seconds is None:
            speed, source, seconds = edge_speed_and_time(
                data.get("length"),
                data.get("maxspeed"),
                data.get("highway"),
                fallback_speeds,
            )
            if seconds is None:
                raise ProjectError("a driving edge has no usable length, so travel time cannot be calculated")
            data["speed_kph"] = speed
            data["speed_source"] = source
        data["travel_time_seconds"] = seconds
    return graph


def snap_coordinates(
    graph: nx.MultiDiGraph,
    longitudes: list[float],
    latitudes: list[float],
    analysis_crs: str,
    max_snap_meters: float,
) -> pd.DataFrame:
    """Snap each coordinate to the nearest driving node within the maximum distance."""
    if len(longitudes) != len(latitudes):
        raise ProjectError("longitudes and latitudes must have the same length")
    node_ids, node_x, node_y = _node_arrays(graph, analysis_crs)
    if not node_ids:
        raise ProjectError("the driving graph has no node coordinates")
    if not longitudes:
        return pd.DataFrame(columns=["node_id", "snap_distance_m", "snapped"])
    points = gpd.GeoSeries(
        [Point(lon, lat) for lon, lat in zip(longitudes, latitudes, strict=True)],
        crs=STORAGE_CRS,
    ).to_crs(analysis_crs)
    point_xy = np.column_stack([points.x.to_numpy(), points.y.to_numpy()])
    node_xy = np.column_stack([node_x, node_y])
    nearest, distance = _nearest_distances(point_xy, node_xy)
    rows = []
    for index, node_index in enumerate(nearest):
        accepted = float(distance[index]) <= max_snap_meters
        rows.append(
            {
                "node_id": node_ids[int(node_index)] if accepted else "",
                "snap_distance_m": float(distance[index]),
                "snapped": bool(accepted),
            }
        )
    return pd.DataFrame(rows)


def travel_minutes_from(graph: nx.MultiDiGraph, source) -> dict[object, float]:
    """Shortest driving time, in minutes, from one node to every reachable node."""
    if source not in graph:
        raise ProjectError(f"travel time source {source} is not in the driving graph")
    seconds = nx.single_source_dijkstra_path_length(
        graph,
        source,
        weight="travel_time_seconds",
    )
    return {node: float(value) / 60.0 for node, value in seconds.items()}


def lookup_minutes(minutes: dict[object, float], node_id: object) -> float | None:
    """Find a node even when a table stored its id as text or a NumPy integer."""
    if node_id in minutes:
        return minutes[node_id]
    text = str(node_id).strip()
    if text in minutes:
        return minutes[text]
    try:
        number = int(text)
    except (TypeError, ValueError):
        return None
    return minutes.get(number)


def coerce_node(graph: nx.MultiDiGraph, node_id: object):
    """Match a stored node id to the graph's own id type."""
    if node_id in graph:
        return node_id
    text = str(node_id).strip()
    if text in graph:
        return text
    try:
        number = int(text)
    except (TypeError, ValueError):
        return None
    if number in graph:
        return number
    return None


def _node_arrays(graph: nx.MultiDiGraph, analysis_crs: str) -> tuple[list, np.ndarray, np.ndarray]:
    node_ids = []
    longitudes = []
    latitudes = []
    for node_id, data in graph.nodes(data=True):
        if "x" not in data or "y" not in data:
            continue
        node_ids.append(node_id)
        longitudes.append(float(data["x"]))
        latitudes.append(float(data["y"]))
    if not node_ids:
        return [], np.array([]), np.array([])
    projected = gpd.GeoSeries(
        [Point(lon, lat) for lon, lat in zip(longitudes, latitudes, strict=True)],
        crs=STORAGE_CRS,
    ).to_crs(analysis_crs)
    return node_ids, projected.x.to_numpy(), projected.y.to_numpy()


def _nearest_distances(point_xy: np.ndarray, node_xy: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    count = len(point_xy)
    nearest = np.empty(count, dtype=int)
    distance = np.empty(count, dtype=float)
    chunk = 2000
    for start in range(0, count, chunk):
        stop = min(start + chunk, count)
        delta = point_xy[start:stop, None, :] - node_xy[None, :, :]
        dist2 = np.einsum("ijk,ijk->ij", delta, delta)
        chosen = dist2.argmin(axis=1)
        nearest[start:stop] = chosen
        distance[start:stop] = np.sqrt(dist2[np.arange(stop - start), chosen])
    return nearest, distance


def _positive_float(value: object) -> float | None:
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(number) or number <= 0:
        return None
    return number
