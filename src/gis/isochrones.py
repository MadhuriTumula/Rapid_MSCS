"""Network service areas from reachable driving edges.

The polygon is a narrow buffer around edges that can be entered and traversed
within the time threshold. The buffer only turns the road corridor into a
polygon for mapping. It is not a circular radius around the store. Coverage
counts use the travel-time matrix, not containment in this polygon.
"""

import networkx as nx
import geopandas as gpd
from shapely import make_valid, unary_union, wkt
from shapely.geometry import LineString, Point
from shapely.geometry.base import BaseGeometry

from utils.exceptions import ProjectError

STORAGE_CRS = "EPSG:4326"


def service_area_polygon(
    graph: nx.MultiDiGraph,
    source,
    threshold_minutes: float,
    buffer_meters: float,
    analysis_crs: str,
) -> tuple[BaseGeometry, str]:
    """Return the service-area polygon and the method name."""
    if threshold_minutes <= 0 or buffer_meters <= 0:
        raise ProjectError("service-area threshold and buffer must be positive")
    if source not in graph:
        raise ProjectError(f"service-area source {source} is not in the driving graph")
    threshold_seconds = threshold_minutes * 60.0
    times = nx.single_source_dijkstra_path_length(graph, source, weight="travel_time_seconds")
    lines = []
    for u_node, v_node, _key, data in graph.edges(keys=True, data=True):
        reached = times.get(u_node)
        if reached is None:
            continue
        edge_seconds = float(data["travel_time_seconds"])
        if reached + edge_seconds <= threshold_seconds + 1e-9:
            lines.append(_edge_line(graph, u_node, v_node, data))
    if not lines:
        return _buffer_node(graph, source, buffer_meters, analysis_crs), "store_node_buffer_no_reachable_edge"
    projected = gpd.GeoSeries(lines, crs=STORAGE_CRS).to_crs(analysis_crs)
    corridor = unary_union(list(projected.buffer(buffer_meters)))
    polygon = gpd.GeoSeries([corridor], crs=analysis_crs).to_crs(STORAGE_CRS).iloc[0]
    return make_valid(polygon), "reachable_edge_buffer"


def _edge_line(graph, u_node, v_node, data) -> LineString:
    geometry = data.get("geometry")
    if isinstance(geometry, BaseGeometry):
        return geometry
    if isinstance(geometry, str) and geometry.strip():
        return wkt.loads(geometry)
    return LineString([_node_xy(graph, u_node), _node_xy(graph, v_node)])


def _buffer_node(graph, source, buffer_meters: float, analysis_crs: str) -> BaseGeometry:
    point = Point(_node_xy(graph, source))
    buffered = gpd.GeoSeries([point], crs=STORAGE_CRS).to_crs(analysis_crs).buffer(buffer_meters)
    return make_valid(buffered.to_crs(STORAGE_CRS).iloc[0])


def _node_xy(graph, node) -> tuple[float, float]:
    data = graph.nodes[node]
    return float(data["x"]), float(data["y"])
