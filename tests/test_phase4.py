"""Phase 4 network travel time and capacitated assignment."""

import math

import geopandas as gpd
import networkx as nx
import pytest
from shapely.geometry import LineString, Point

from gis.isochrones import service_area_polygon
from gis.network_times import snap_coordinates, travel_minutes_from
from optimization.assignment import HouseholdAccess, assign_households, store_capacity


def _line_graph() -> nx.MultiDiGraph:
    graph = nx.MultiDiGraph()
    graph.add_node(1, x=-84.37, y=33.85)
    graph.add_node(2, x=-84.37 + 0.001081, y=33.85)
    graph.add_node(3, x=-84.37 + 0.05406, y=33.85)
    graph.add_edge(
        1,
        2,
        travel_time_seconds=60.0,
        geometry=LineString([(-84.37, 33.85), (-84.37 + 0.001081, 33.85)]),
    )
    graph.add_edge(
        2,
        3,
        travel_time_seconds=3600.0,
        geometry=LineString([(-84.37 + 0.001081, 33.85), (-84.37 + 0.05406, 33.85)]),
    )
    return graph


def test_travel_time_follows_the_road_edge() -> None:
    minutes = travel_minutes_from(_line_graph(), 1)
    assert minutes[2] == pytest.approx(1.0)
    assert minutes[3] == pytest.approx(61.0)
    straight_line_minutes = (5.0 / 30.0) * 60.0
    assert minutes[3] > straight_line_minutes


def test_service_area_follows_reachable_edges_not_a_circle() -> None:
    polygon, method = service_area_polygon(_line_graph(), 1, 2, 30, "EPSG:32616")
    assert method == "reachable_edge_buffer"
    projected = gpd.GeoSeries([polygon], crs="EPSG:4326").to_crs("EPSG:32616")
    min_x, min_y, max_x, max_y = projected.iloc[0].bounds
    assert max_x - min_x < 1000
    assert float(projected.area.iloc[0]) < 100_000
    circle = Point(-84.37, 33.85)
    circle_area = float(
        gpd.GeoSeries([circle], crs="EPSG:4326").to_crs("EPSG:32616").buffer(5000).area.iloc[0]
    )
    assert float(projected.area.iloc[0]) < circle_area / 10


def test_snap_rejects_a_distant_point() -> None:
    graph = nx.MultiDiGraph()
    graph.add_node(1, x=-84.37, y=33.85)
    near = snap_coordinates(graph, [-84.37], [33.85], "EPSG:32616", 250)
    far = snap_coordinates(graph, [-84.30], [33.85], "EPSG:32616", 250)
    assert bool(near.loc[0, "snapped"]) is True
    assert bool(far.loc[0, "snapped"]) is False
    assert far.loc[0, "node_id"] == ""


def test_assignment_respects_capacity_and_ignores_an_unsnapped_point() -> None:
    access = [
        HouseholdAccess("h1", True, 10, "n1", {"A": 1, "B": 9}),
        HouseholdAccess("h2", True, 12, "n2", {"A": 2, "B": 3}),
        HouseholdAccess("h3", True, 15, "n3", {"A": 4, "B": 4}),
        HouseholdAccess("h4", True, 20, "n4", {"A": 25, "B": None}),
        HouseholdAccess("h5", False, 900, "", {"A": 1, "B": 1}),
    ]
    assigned = {item.household_id: item for item in assign_households(access, ["A", "B"], 10, 1)}
    assert assigned["h1"].assigned_store_id == "A"
    assert assigned["h2"].assigned_store_id == "B"
    assert assigned["h2"].capacity_blocked_store_id == "A"
    assert assigned["h3"].unserved_reason == "capacity"
    assert assigned["h4"].unserved_reason == "beyond_travel_threshold"
    assert assigned["h5"].unserved_reason == "beyond_snap_distance"
    assert assigned["h5"].assignment_status == "unserved"


def test_store_capacity_is_the_floor_of_the_share() -> None:
    assert store_capacity(10, 0.4) == 4
    with pytest.raises(Exception):
        store_capacity(10, 0)
    assert math.floor(12213 * 0.4) == store_capacity(12213, 0.4)
