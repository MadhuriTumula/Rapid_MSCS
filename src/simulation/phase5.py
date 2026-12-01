"""Run Phase 5: delivery zones, driver roster, and strategy checks.

Execute from the repository root after Phase 4:

    .venv/bin/python -m simulation.phase5
"""

import sys
import time
from pathlib import Path

import geopandas as gpd
import osmnx as ox
import pandas as pd
import yaml
from shapely.geometry import Point

from demand.households import read_households
from gis.network_times import (
    coerce_node,
    lookup_minutes,
    prepare_travel_graph,
    snap_coordinates,
    travel_minutes_from,
)
from gis.phase4 import _read_stores
from gis.study_area import read_study_geometry
from gis.zones import build_zone_geometries
from simulation.driver_state_model import Driver, exercise_driver, strategy_document
from simulation.roster import build_roster
from utils.config import STRATEGY_IDS, load_project
from utils.exceptions import ProjectError
from utils.logging import configure_logging

STORAGE_CRS = "EPSG:4326"


def run_phase5(project_root: Path | None = None) -> dict[str, object]:
    """Build zones and a driver roster for each strategy, then exercise the rules."""
    started = time.perf_counter()
    config = load_project(project_root)
    logger = configure_logging(config.project_root)
    geography_paths = config.geography.resolved_outputs(config.project_root)
    demand_paths = config.demand.resolved_outputs(config.project_root)
    service_paths = config.service.resolved_outputs(config.project_root)
    output_paths = config.operations.resolved_outputs(config.project_root)
    if not service_paths["assignment"].is_file():
        raise ProjectError("Phase 5 requires the Phase 4 household assignment")
    study = read_study_geometry(config.study_area.boundary_path)
    households = read_households(demand_paths["households_csv"])
    block_groups = gpd.read_file(geography_paths["block_groups"])
    zones = build_zone_geometries(
        households,
        block_groups,
        study,
        analysis_crs=config.study_area.analysis_crs,
        zone_count=config.operations.zones.zone_count,
        iterations=config.operations.zones.kmeans_iterations,
        seed=config.demand.random_seed,
        seed_offset=config.demand.seed_offsets.zones,
    )
    stores = _read_stores(
        config.study_area.outputs.resolved(config.project_root)["stores_cleaned"],
        geography_paths["store_snap"],
    )
    graph = prepare_travel_graph(
        ox.load_graphml(geography_paths["road_network"]),
        config.geography.fallback_speed_kph,
    )
    for store in stores:
        if not store["serves"]:
            continue
        node = coerce_node(graph, store["node_id"])
        if node is None:
            raise ProjectError(f"snapped node {store['node_id']} for {store['store_id']} is not in the graph")
        store["graph_node"] = node
    assignment = pd.read_csv(service_paths["assignment"], dtype={"household_id": str, "assigned_store_id": str})
    zones, pairs = _attach_stores(
        zones,
        stores,
        graph,
        assignment,
        households,
        config.study_area.analysis_crs,
        config.geography.max_snap_meters,
        config.operations.zones.zone_store_max_minutes,
    )
    roster_stores = [
        {
            "store_id": store["store_id"],
            "latitude": store["latitude"],
            "longitude": store["longitude"],
            "zone_id": store["zone_id"],
        }
        for store in stores
        if store["serves"]
    ]
    roster_zones = [
        {
            "zone_id": row.zone_id,
            "latitude": row.anchor_latitude,
            "longitude": row.anchor_longitude,
            "anchor_id": row.anchor_id,
            "eligible_store_ids": tuple(
                pair["store_id"] for pair in pairs if pair["zone_id"] == row.zone_id and pair["eligible"] == "true"
            ),
        }
        for row in zones.itertuples(index=False)
    ]
    drivers = build_roster(
        roster_stores,
        roster_zones,
        driver_count=config.operations.driver_count,
        shift_start_hour=config.operations.shift_start_hour,
        shift_end_hour=config.operations.shift_end_hour,
        max_batch_orders=config.operations.max_batch_orders,
    )
    checks = _exercise(drivers)
    _write_yaml(
        output_paths["driver_config"],
        {
            "data_class": "synthetic",
            "random_seed": config.demand.random_seed,
            "seed_offset": config.demand.seed_offsets.zones,
            "driver_count_per_strategy": config.operations.driver_count,
            "shift_start_hour": config.operations.shift_start_hour,
            "shift_end_hour": config.operations.shift_end_hour,
            "capacity_orders": config.operations.driver_capacity_orders,
            "max_batch_orders": config.operations.max_batch_orders,
            "note": (
                "Synthetic drivers for three alternative fleets. "
                "They are not observed workers, and the fleets are not additive."
            ),
            "drivers": [driver.as_dict() for driver in drivers],
        },
    )
    _write_yaml(output_paths["driver_strategy_config"], strategy_document())
    _read_back(output_paths["driver_config"], drivers)
    zones.to_file(output_paths["delivery_zones"], driver="GeoJSON")
    pair_frame = pd.DataFrame(pairs)
    pair_frame.to_csv(output_paths["zone_store_assignment"], index=False)
    check_frame = pd.DataFrame(checks)
    output_paths["driver_checks"].parent.mkdir(parents=True, exist_ok=True)
    check_frame.to_csv(output_paths["driver_checks"], index=False)
    logger.info(
        "Phase 5 zones=%s drivers=%s checks=%s",
        len(zones),
        len(drivers),
        len(checks),
    )
    return {
        "zones": len(zones),
        "drivers": len(drivers),
        "drivers_per_strategy": config.operations.driver_count,
        "checks": len(checks),
        "runtime_seconds": round(time.perf_counter() - started, 2),
    }


def _attach_stores(zones, stores, graph, assignment, households, analysis_crs, max_snap, max_minutes):
    projected_zones = zones.to_crs(analysis_crs)
    zone_nodes = {}
    for index, zone in zones.iterrows():
        point = zone.geometry.representative_point()
        snap = snap_coordinates(graph, [point.x], [point.y], analysis_crs, max_snap).iloc[0]
        zone_nodes[zone["zone_id"]] = snap
    for store in stores:
        if not store["serves"]:
            store["zone_id"] = ""
            store["minutes_by_zone"] = {}
            continue
        minutes = travel_minutes_from(graph, store["graph_node"])
        store["minutes_by_zone"] = {}
        best = None
        for _, zone in projected_zones.iterrows():
            store_point = gpd.GeoSeries(
                [Point(store["longitude"], store["latitude"])],
                crs=STORAGE_CRS,
            ).to_crs(analysis_crs).iloc[0]
            distance = float(zone.geometry.distance(store_point))
            snap = zone_nodes[zone["zone_id"]]
            travel = None
            if bool(snap["snapped"]):
                travel = lookup_minutes(minutes, snap["node_id"])
            store["minutes_by_zone"][zone["zone_id"]] = travel
            if best is None or distance < best[0]:
                best = (distance, zone["zone_id"])
        store["zone_id"] = best[1]
        store["zone_distance_m"] = best[0]
    household_zones = _household_counts(zones, assignment, households)
    anchors = {}
    for _, zone in zones.iterrows():
        primary = [
            store
            for store in stores
            if store["serves"] and store["zone_id"] == zone["zone_id"] and store.get("zone_distance_m", 999) <= 1
        ]
        if not primary:
            primary = [store for store in stores if store["serves"] and store["zone_id"] == zone["zone_id"]]
        if primary:
            chosen = sorted(
                primary,
                key=lambda store: (
                    -household_zones.get((zone["zone_id"], store["store_id"]), 0),
                    store["store_id"],
                ),
            )[0]
            anchors[zone["zone_id"]] = {
                "anchor_type": "store",
                "anchor_id": chosen["store_id"],
                "anchor_latitude": chosen["latitude"],
                "anchor_longitude": chosen["longitude"],
            }
        else:
            point = zone.geometry.representative_point()
            anchors[zone["zone_id"]] = {
                "anchor_type": "zone_interior",
                "anchor_id": zone["zone_id"],
                "anchor_latitude": float(point.y),
                "anchor_longitude": float(point.x),
            }
    zones = zones.copy()
    for column in ("anchor_type", "anchor_id", "anchor_latitude", "anchor_longitude"):
        zones[column] = zones["zone_id"].map(lambda zone_id, column=column: anchors[zone_id][column])
    pairs = []
    for _, zone in zones.iterrows():
        for store in stores:
            if not store["serves"]:
                continue
            travel = store["minutes_by_zone"].get(zone["zone_id"])
            primary = store["zone_id"] == zone["zone_id"] and store.get("zone_distance_m", 999) <= 1
            within_time = travel is not None and travel <= max_minutes
            eligible = primary or within_time
            if primary:
                relationship = "primary"
            elif within_time:
                relationship = "travel_time"
            else:
                relationship = "outside"
            pairs.append(
                {
                    "zone_id": zone["zone_id"],
                    "store_id": store["store_id"],
                    "store_name": store["name"],
                    "verification_status": store["verification_status"],
                    "relationship": relationship,
                    "travel_time_minutes": "" if travel is None else round(float(travel), 4),
                    "eligible": "true" if eligible else "false",
                    "zone_anchor_id": zone["anchor_id"],
                    "data_class": "derived",
                }
            )
    return zones, pairs


def _household_counts(zones, assignment, households) -> dict[tuple[str, str], int]:
    members = {}
    for _, zone in zones.iterrows():
        geoids = set(zone["block_group_geoids"].split(";")) if zone["block_group_geoids"] else set()
        members[zone["zone_id"]] = geoids
    merged = assignment.merge(households[["household_id", "block_group"]], on="household_id", how="left")
    merged = merged[merged["assignment_status"] == "assigned"]
    counts: dict[tuple[str, str], int] = {}
    for _, row in merged.iterrows():
        for zone_id, geoids in members.items():
            if str(row["block_group"]) in geoids:
                key = (zone_id, str(row["assigned_store_id"]))
                counts[key] = counts.get(key, 0) + 1
    return counts


def _exercise(drivers: list[Driver]) -> list[dict]:
    rows = []
    for strategy_id in STRATEGY_IDS:
        sample = next((driver for driver in drivers if driver.strategy_id == strategy_id), None)
        if sample is None:
            raise ProjectError(f"no driver was created for {strategy_id}")
        customer = (sample.latitude + 0.01, sample.longitude + 0.01)
        rows.extend(exercise_driver(sample, customer))
    if any(row["result"] != "pass" for row in rows):
        raise ProjectError("a driver strategy check failed")
    return rows


def _write_yaml(path: Path, document: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")


def _read_back(path: Path, drivers: list[Driver]) -> None:
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    rebuilt = [Driver.from_dict(item) for item in loaded["drivers"]]
    if [item.driver_id for item in rebuilt] != [item.driver_id for item in drivers]:
        raise ProjectError("driver_config.yaml did not round-trip the roster")
    for original, restored in zip(drivers, rebuilt, strict=True):
        if original.strategy_id != restored.strategy_id or original.state != restored.state:
            raise ProjectError(f"{original.driver_id} changed when read back from driver_config.yaml")
        if abs(original.latitude - restored.latitude) > 1e-7 or abs(original.longitude - restored.longitude) > 1e-7:
            raise ProjectError(f"{original.driver_id} location changed when read back")


def main(argv: list[str] | None = None) -> None:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments:
        raise SystemExit(f"Unknown arguments: {arguments}")
    summary = run_phase5()
    print(
        "Phase 5 zones: "
        f"{summary['zones']}. Drivers per strategy: {summary['drivers_per_strategy']}. "
        f"Strategy checks passed: {summary['checks']}."
    )
    print(f"Runtime seconds: {summary['runtime_seconds']}.")


if __name__ == "__main__":
    main()
