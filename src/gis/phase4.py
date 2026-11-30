"""Run Phase 4: network travel times, service areas, and store assignment.

Execute from the repository root after Phase 3:

    .venv/bin/python -m gis.phase4
"""

import sys
import time
from pathlib import Path

import geopandas as gpd
import osmnx as ox
import pandas as pd
from shapely import make_valid, unary_union

from demand.households import read_households
from demand.orders import ORDER_COLUMNS
from gis.coverage import area_weighted_total
from gis.isochrones import service_area_polygon
from gis.network_times import (
    coerce_node,
    lookup_minutes,
    prepare_travel_graph,
    snap_coordinates,
    travel_minutes_from,
)
from gis.study_area import read_study_geometry
from optimization.assignment import HouseholdAccess, assign_households, store_capacity
from utils.config import load_project
from utils.exceptions import ProjectError
from utils.logging import configure_logging
from visualization.charts import write_grouped_bar_html
from visualization.service_maps import write_service_map

STORE_COLORS = ("#1b4f72", "#0e6655", "#b9770e", "#6c3483", "#922b21")
FILL_OPACITY = {10: 0.45, 15: 0.32, 20: 0.22, 30: 0.12}
TRAVEL_TIME_BASIS = "edge_length_and_speed_estimate"


def run_phase4(project_root: Path | None = None) -> dict[str, object]:
    """Snap households, assign stores, and write the coverage outputs."""
    started = time.perf_counter()
    config = load_project(project_root)
    logger = configure_logging(config.project_root)
    geography_paths = config.geography.resolved_outputs(config.project_root)
    demand_paths = config.demand.resolved_outputs(config.project_root)
    service_paths = config.service.resolved_outputs(config.project_root)
    study = read_study_geometry(config.study_area.boundary_path)
    households = read_households(demand_paths["households_csv"])
    orders = _read_orders(demand_paths["orders_csv"])
    stores = _read_stores(
        config.study_area.outputs.resolved(config.project_root)["stores_cleaned"],
        geography_paths["store_snap"],
    )
    graph = prepare_travel_graph(
        ox.load_graphml(geography_paths["road_network"]),
        config.geography.fallback_speed_kph,
    )
    block_groups = gpd.read_file(geography_paths["block_groups"])
    access, matrix = _travel_matrix(
        graph,
        households,
        stores,
        config.study_area.analysis_crs,
        config.geography.max_snap_meters,
        config.service.assignment_threshold_minutes,
    )
    capacity = store_capacity(len(households), config.service.max_household_share)
    assignments = assign_households(
        access,
        [store["store_id"] for store in stores if store["serves"]],
        config.service.assignment_threshold_minutes,
        capacity,
    )
    assignment_frame = pd.DataFrame(item.as_dict() for item in assignments)
    orders = _apply_assignment(orders, assignment_frame)
    orders.to_csv(demand_paths["orders_csv"], index=False)
    service_areas = _service_areas(
        graph,
        stores,
        access,
        config.service.travel_time_thresholds_minutes,
        config.service.isochrone_edge_buffer_meters,
        config.study_area.analysis_crs,
    )
    coverage = _coverage_table(
        households,
        orders,
        access,
        assignments,
        service_areas,
        block_groups,
        study,
        stores,
        config,
        capacity,
        time.perf_counter() - started,
    )
    _write_table(matrix, service_paths["travel_times"])
    _write_table(assignment_frame, service_paths["assignment"])
    unserved = _unserved_table(households, assignment_frame)
    _write_table(unserved, service_paths["unserved"])
    service_paths["service_areas"].parent.mkdir(parents=True, exist_ok=True)
    service_areas.to_file(service_paths["service_areas"], driver="GeoJSON")
    _write_table(coverage, service_paths["coverage_summary"])
    write_service_map(
        service_areas,
        pd.DataFrame(stores),
        unserved,
        study,
        service_paths["service_map"],
    )
    _write_coverage_chart(coverage, service_paths["coverage_chart"])
    assigned = int(assignment_frame["assignment_status"].eq("assigned").sum())
    logger.info(
        "Phase 4 assigned=%s unserved=%s capacity_per_store=%s",
        assigned,
        len(households) - assigned,
        capacity,
    )
    return {
        "households": len(households),
        "assigned": assigned,
        "unserved": len(households) - assigned,
        "capacity_per_store": capacity,
        "stores": len(stores),
        "runtime_seconds": round(time.perf_counter() - started, 2),
    }


def _read_orders(path: Path) -> pd.DataFrame:
    if not path.is_file():
        raise ProjectError(f"Synthetic orders were not found: {path}. Run Phase 3 first.")
    frame = pd.read_csv(path, dtype={"order_id": str, "household_id": str, "assigned_store_id": str})
    missing = [column for column in ORDER_COLUMNS if column not in frame.columns]
    if missing:
        raise ProjectError(f"Synthetic orders are missing columns: {missing}")
    if not frame.empty and not frame["data_class"].eq("synthetic").all():
        raise ProjectError("Order rows must be labeled synthetic")
    return frame


def _read_stores(stores_path: Path, snap_path: Path) -> list[dict]:
    stores = gpd.read_file(stores_path)
    snap = pd.read_csv(snap_path, dtype=str)
    snap["snapped"] = snap["snapped"].str.lower().eq("true")
    merged = stores.merge(
        snap[["store_id", "node_id", "snap_distance_m", "snapped"]],
        on="store_id",
        how="left",
    )
    rows = []
    for _, store in merged.iterrows():
        snapped = bool(store.get("snapped")) and str(store.get("node_id") or "") not in {"", "nan"}
        rows.append(
            {
                "store_id": str(store["store_id"]),
                "name": str(store.get("name") or store["store_id"]),
                "verification_status": str(store.get("verification_status") or ""),
                "latitude": float(store["latitude"]),
                "longitude": float(store["longitude"]),
                "node_id": str(store.get("node_id") or ""),
                "snap_distance_m": store.get("snap_distance_m") or "",
                "serves": snapped,
            }
        )
    rows.sort(key=lambda item: item["store_id"])
    if not any(item["serves"] for item in rows):
        raise ProjectError("no selected store is snapped to the driving network")
    return rows


def _travel_matrix(graph, households, stores, analysis_crs, max_snap_meters, threshold) -> tuple[list, pd.DataFrame]:
    snapped = snap_coordinates(
        graph,
        households["longitude"].astype(float).tolist(),
        households["latitude"].astype(float).tolist(),
        analysis_crs,
        max_snap_meters,
    )
    minutes_by_store = {}
    for store in stores:
        if not store["serves"]:
            continue
        node = coerce_node(graph, store["node_id"])
        if node is None:
            raise ProjectError(f"snapped node {store['node_id']} for {store['store_id']} is not in the graph")
        store["graph_node"] = node
        minutes_by_store[store["store_id"]] = travel_minutes_from(graph, node)
    access: list[HouseholdAccess] = []
    matrix_rows = []
    for index, household in households.reset_index(drop=True).iterrows():
        snap = snapped.iloc[int(index)]
        household_snapped = bool(snap["snapped"])
        node_id = snap["node_id"] if household_snapped else ""
        times = {}
        for store in stores:
            if not store["serves"]:
                continue
            minutes = None
            if household_snapped:
                minutes = lookup_minutes(minutes_by_store[store["store_id"]], node_id)
            times[store["store_id"]] = minutes
            matrix_rows.append(
                {
                    "household_id": household["household_id"],
                    "store_id": store["store_id"],
                    "store_name": store["name"],
                    "verification_status": store["verification_status"],
                    "household_node_id": node_id,
                    "store_node_id": store["graph_node"],
                    "snap_distance_m": round(float(snap["snap_distance_m"]), 2),
                    "household_snapped": household_snapped,
                    "travel_time_minutes": "" if minutes is None else round(float(minutes), 4),
                    "reachable": minutes is not None,
                    "within_assignment_threshold": minutes is not None and minutes <= threshold,
                    "travel_time_basis": TRAVEL_TIME_BASIS,
                    "analysis_crs": analysis_crs,
                    "storage_crs": "EPSG:4326",
                    "data_class": "derived",
                }
            )
        access.append(
            HouseholdAccess(
                household_id=str(household["household_id"]),
                snapped=household_snapped,
                snap_distance_m=float(snap["snap_distance_m"]),
                household_node_id="" if node_id == "" else str(node_id),
                times_minutes=times,
            )
        )
    return access, pd.DataFrame(matrix_rows)


def _apply_assignment(orders: pd.DataFrame, assignment: pd.DataFrame) -> pd.DataFrame:
    lookup = assignment.set_index("household_id")
    updated = orders.copy()
    if updated.empty:
        return updated
    missing = ~updated["household_id"].isin(lookup.index)
    if missing.any():
        raise ProjectError("an order household has no assignment status")
    updated["assigned_store_id"] = updated["household_id"].map(lookup["assigned_store_id"]).fillna("")
    updated["assignment_status"] = updated["household_id"].map(lookup["assignment_status"])
    updated["unserved_reason"] = updated["household_id"].map(lookup["unserved_reason"]).fillna("")
    assigned = updated["assignment_status"].eq("assigned")
    if assigned.any() and updated.loc[assigned, "assigned_store_id"].eq("").any():
        raise ProjectError("an assigned order is missing its store")
    if updated["assignment_status"].eq("pending_store_assignment").any():
        raise ProjectError("store assignment did not update every order")
    return updated[list(ORDER_COLUMNS)]


def _service_areas(graph, stores, access, thresholds, buffer_meters, analysis_crs) -> gpd.GeoDataFrame:
    by_household = {item.household_id: item for item in access}
    rows = []
    for store_index, store in enumerate(store for store in stores if store["serves"]):
        color = STORE_COLORS[store_index % len(STORE_COLORS)]
        for threshold in thresholds:
            polygon, method = service_area_polygon(
                graph,
                store["graph_node"],
                threshold,
                buffer_meters,
                analysis_crs,
            )
            households_within = sum(
                1
                for item in by_household.values()
                if _within_store(item, store["store_id"], threshold)
            )
            rows.append(
                {
                    "store_id": store["store_id"],
                    "store_name": store["name"],
                    "verification_status": store["verification_status"],
                    "threshold_minutes": threshold,
                    "method": method,
                    "buffer_meters": buffer_meters,
                    "households_within_threshold": households_within,
                    "color": color,
                    "fill_opacity": FILL_OPACITY.get(threshold, 0.2),
                    "analysis_crs": analysis_crs,
                    "storage_crs": "EPSG:4326",
                    "data_class": "derived",
                    "geometry": make_valid(polygon),
                }
            )
    if not rows:
        raise ProjectError("no service area could be built")
    return gpd.GeoDataFrame(rows, geometry="geometry", crs="EPSG:4326")


def _coverage_table(
    households,
    orders,
    access,
    assignments,
    service_areas,
    block_groups,
    study,
    stores,
    config,
    capacity,
    elapsed,
) -> pd.DataFrame:
    population_column = f"{config.demand.households.population_column}_parsed"
    status_column = f"{config.demand.households.population_column}_status"
    study_population, skipped = area_weighted_total(
        block_groups,
        study,
        config.study_area.analysis_crs,
        population_column,
        status_column,
    )
    order_counts = _orders_by_household(orders, config.demand.scenario_names)
    rows = []
    access_by_id = {item.household_id: item for item in access}
    household_ids = households["household_id"].astype(str).tolist()
    total_households = len(household_ids)
    for threshold in config.service.travel_time_thresholds_minutes:
        any_ids = [
            household_id
            for household_id in household_ids
            if _within_any(access_by_id[household_id], threshold)
        ]
        rows.append(
            _coverage_row(
                "any_store",
                "Any selected store",
                threshold,
                any_ids,
                total_households,
                order_counts,
                _population_for_threshold(service_areas, block_groups, study, threshold, config, population_column, status_column),
                study_population,
            )
        )
        for store in stores:
            if not store["serves"]:
                continue
            ids = [
                household_id
                for household_id in household_ids
                if _within_store(access_by_id[household_id], store["store_id"], threshold)
            ]
            rows.append(
                _coverage_row(
                    store["store_id"],
                    store["name"],
                    threshold,
                    ids,
                    total_households,
                    order_counts,
                    "",
                    study_population,
                )
            )
    reason_counts = pd.Series([item.unserved_reason for item in assignments if item.assignment_status != "assigned"]).value_counts()
    assigned = sum(item.assignment_status == "assigned" for item in assignments)
    rows.append(
        {
            "record_type": "assignment",
            "store_id": "",
            "store_name": "",
            "threshold_minutes": config.service.assignment_threshold_minutes,
            "households": assigned,
            "household_share": round(assigned / total_households, 6) if total_households else "",
            "demand_weight": assigned,
            "orders_low": "",
            "orders_medium": "",
            "orders_high": "",
            "population_area_weighted": "",
            "population_share": "",
            "population_data_class": "",
            "unserved_households": total_households - assigned,
            "unserved_reason": "",
            "block_group": "",
            "capacity_per_store": capacity,
            "block_groups_skipped_for_missing_population": skipped,
            "note": (
                "Greedy capacitated assignment. Households within a longer coverage "
                "threshold can still be unserved when the assignment threshold or capacity excludes them."
            ),
            "data_class": "derived",
        }
    )
    for reason in ("beyond_snap_distance", "unreachable", "beyond_travel_threshold", "capacity"):
        rows.append(
            {
                "record_type": "unserved_reason",
                "store_id": "",
                "store_name": "",
                "threshold_minutes": config.service.assignment_threshold_minutes,
                "households": int(reason_counts.get(reason, 0)),
                "household_share": "",
                "demand_weight": "",
                "orders_low": "",
                "orders_medium": "",
                "orders_high": "",
                "population_area_weighted": "",
                "population_share": "",
                "population_data_class": "",
                "unserved_households": int(reason_counts.get(reason, 0)),
                "unserved_reason": reason,
                "block_group": "",
                "capacity_per_store": capacity,
                "block_groups_skipped_for_missing_population": skipped,
                "note": "Households left unassigned for this reason.",
                "data_class": "derived",
            }
        )
    underserved = _underserved_block_groups(
        households,
        assignments,
        config.service.underserved_household_share,
    )
    rows.extend(underserved)
    rows.append(
        {
            "record_type": "run",
            "store_id": "",
            "store_name": "",
            "threshold_minutes": "",
            "households": total_households,
            "household_share": "",
            "demand_weight": "",
            "orders_low": "",
            "orders_medium": "",
            "orders_high": "",
            "population_area_weighted": round(study_population, 2),
            "population_share": "",
            "population_data_class": "estimated_value",
            "unserved_households": total_households - assigned,
            "unserved_reason": "",
            "block_group": "",
            "capacity_per_store": capacity,
            "block_groups_skipped_for_missing_population": skipped,
            "note": (
                "Study-area population is the area-weighted ACS total. "
                f"Runtime seconds: {elapsed:.2f}."
            ),
            "data_class": "estimated_value",
        }
    )
    return pd.DataFrame(rows)


def _coverage_row(store_id, store_name, threshold, household_ids, total, order_counts, population, study_population):
    weight = len(household_ids)
    orders = order_counts.reindex(household_ids).fillna(0).sum()
    population_value = "" if population == "" else round(float(population), 2)
    population_share = ""
    if population != "" and study_population > 0:
        population_share = round(float(population) / study_population, 6)
    return {
        "record_type": "threshold_coverage",
        "store_id": store_id,
        "store_name": store_name,
        "threshold_minutes": threshold,
        "households": weight,
        "household_share": round(weight / total, 6) if total else "",
        "demand_weight": weight,
        "orders_low": int(orders.get("low", 0)),
        "orders_medium": int(orders.get("medium", 0)),
        "orders_high": int(orders.get("high", 0)),
        "population_area_weighted": population_value,
        "population_share": population_share,
        "population_data_class": "" if population == "" else "estimated_value",
        "unserved_households": "",
        "unserved_reason": "",
        "block_group": "",
        "capacity_per_store": "",
        "block_groups_skipped_for_missing_population": "",
        "note": (
            "Household counts use network travel time. A household can fall inside "
            "more than one store's threshold. Population, when present, is the "
            "area-weighted ACS estimate inside the study area and the isochrone."
        ),
        "data_class": "derived",
    }


def _population_for_threshold(service_areas, block_groups, study, threshold, config, value_column, status_column):
    polygons = service_areas.loc[service_areas["threshold_minutes"] == threshold, "geometry"]
    if polygons.empty:
        return 0.0
    union = make_valid(unary_union(list(polygons)))
    mask = make_valid(union.intersection(study))
    if mask.is_empty:
        return 0.0
    total, _skipped = area_weighted_total(
        block_groups,
        mask,
        config.study_area.analysis_crs,
        value_column,
        status_column,
    )
    return total


def _orders_by_household(orders: pd.DataFrame, scenarios: tuple[str, ...]) -> pd.DataFrame:
    if orders.empty:
        return pd.DataFrame(columns=list(scenarios))
    counts = (
        orders.groupby(["household_id", "demand_scenario"])
        .size()
        .unstack(fill_value=0)
    )
    return counts.reindex(columns=list(scenarios), fill_value=0)


def _within_any(access: HouseholdAccess, threshold: float) -> bool:
    if not access.snapped:
        return False
    times = [value for value in access.times_minutes.values() if value is not None]
    return bool(times) and min(times) <= threshold


def _within_store(access: HouseholdAccess, store_id: str, threshold: float) -> bool:
    if not access.snapped:
        return False
    minutes = access.times_minutes.get(store_id)
    return minutes is not None and minutes <= threshold


def _underserved_block_groups(households, assignments, share_threshold: float) -> list[dict]:
    status = {item.household_id: item.assignment_status for item in assignments}
    frame = households[["household_id", "block_group"]].copy()
    frame["unserved"] = frame["household_id"].map(status).ne("assigned")
    rows = []
    for block_group, group in frame.groupby(frame["block_group"].astype(str)):
        share = float(group["unserved"].mean()) if len(group) else 0.0
        if share + 1e-12 < share_threshold:
            continue
        rows.append(
            {
                "record_type": "underserved_block_group",
                "store_id": "",
                "store_name": "",
                "threshold_minutes": "",
                "households": len(group),
                "household_share": round(share, 6),
                "demand_weight": len(group),
                "orders_low": "",
                "orders_medium": "",
                "orders_high": "",
                "population_area_weighted": "",
                "population_share": "",
                "population_data_class": "",
                "unserved_households": int(group["unserved"].sum()),
                "unserved_reason": "",
                "block_group": block_group,
                "capacity_per_store": "",
                "block_groups_skipped_for_missing_population": "",
                "note": "At least the configured share of synthetic households in this block group is unassigned.",
                "data_class": "derived",
            }
        )
    if not rows:
        rows.append(
            {
                "record_type": "underserved_block_group",
                "store_id": "",
                "store_name": "",
                "threshold_minutes": "",
                "households": 0,
                "household_share": 0,
                "demand_weight": 0,
                "orders_low": "",
                "orders_medium": "",
                "orders_high": "",
                "population_area_weighted": "",
                "population_share": "",
                "population_data_class": "",
                "unserved_households": 0,
                "unserved_reason": "",
                "block_group": "",
                "capacity_per_store": "",
                "block_groups_skipped_for_missing_population": "",
                "note": "No block group reached the underserved share.",
                "data_class": "derived",
            }
        )
    return rows


def _unserved_table(households: pd.DataFrame, assignment: pd.DataFrame) -> pd.DataFrame:
    merged = assignment.merge(
        households[["household_id", "latitude", "longitude", "block_group", "demand_weight"]],
        on="household_id",
        how="left",
    )
    unserved = merged[merged["assignment_status"] != "assigned"].copy()
    columns = [
        "household_id",
        "latitude",
        "longitude",
        "block_group",
        "demand_weight",
        "assignment_status",
        "unserved_reason",
        "nearest_store_id",
        "nearest_travel_time_minutes",
        "snap_distance_m",
        "household_snapped",
        "data_class",
    ]
    if unserved.empty:
        return pd.DataFrame(columns=columns)
    return unserved[columns]


def _write_coverage_chart(coverage: pd.DataFrame, destination: Path) -> None:
    thresholds = [10, 15, 20, 30]
    subset = coverage[coverage["record_type"] == "threshold_coverage"]
    categories = [str(threshold) for threshold in thresholds]
    series = []
    colors = ["#922b21", *STORE_COLORS]
    for index, (store_id, group) in enumerate(subset.groupby("store_id", sort=False)):
        name = "Any store" if store_id == "any_store" else f"{group['store_name'].iloc[0]} ({store_id})"
        values = []
        for threshold in thresholds:
            match = group[group["threshold_minutes"] == threshold]
            values.append(float(match["households"].iloc[0]) if not match.empty else 0.0)
        series.append((name, values, colors[index % len(colors)]))
    write_grouped_bar_html(
        destination,
        title="Households within estimated driving time",
        categories=categories,
        series=series,
        y_label="Households",
        note=(
            "Counts use the road-network travel-time matrix. A household can be counted "
            "for more than one store. Any selected store is the household's best time. "
            "These times are speed estimates, not traffic observations."
        ),
    )


def _write_table(frame: pd.DataFrame, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(destination, index=False)


def main(argv: list[str] | None = None) -> None:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments:
        raise SystemExit(f"Unknown arguments: {arguments}")
    summary = run_phase4()
    print(
        "Phase 4 assignment: "
        f"{summary['assigned']} assigned, {summary['unserved']} unserved, "
        f"capacity {summary['capacity_per_store']} households per store."
    )
    print(f"Runtime seconds: {summary['runtime_seconds']}.")


if __name__ == "__main__":
    main()
