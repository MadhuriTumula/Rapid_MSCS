"""Run Phase 6: dispatch, routing, and order batching.

Execute from the repository root after Phases 3, 4, and 5:

    .venv/bin/python -m optimization.phase6
"""

import dataclasses
import sys
import time
from pathlib import Path

import geopandas as gpd
import numpy as np
import osmnx as ox
import pandas as pd
import yaml

from demand.households import read_households
from gis.network_times import coerce_node, prepare_travel_graph, snap_coordinates
from gis.phase4 import _read_stores
from gis.study_area import read_study_geometry
from optimization.dispatch_engine import METHODS, EngineSettings, RunSpec, run_dispatch
from optimization.dispatch_model import OrderState, RoundSettings
from optimization.feasibility import check_run
from optimization.node_times import NodeTimes
from simulation.driver_state_model import STRATEGY_RULES, Driver
from utils.config import STRATEGY_IDS, load_project
from utils.exceptions import ProjectError
from utils.logging import configure_logging
from visualization.dispatch_maps import write_dispatch_map

TIME_BASIS = "minutes_after_local_midnight"
UNSERVED_REASONS = (
    "no_store_assignment",
    "no_return_path_from_household",
    "outside_driver_shifts",
    "deadline_passed",
    "driver_shifts_ended",
    "end_of_operating_day",
)


@dataclasses.dataclass
class DispatchInputs:
    """Network, stores, households, zones, and drivers shared by Phases 6 and 7."""

    graph: object
    times: NodeTimes
    table_seconds: float
    stores: list
    store_nodes: dict
    households: pd.DataFrame
    household_nodes: dict
    household_zone: dict
    zones: gpd.GeoDataFrame
    households_by_store: dict
    household_store: dict
    drivers: list
    driver_nodes: dict
    home_nodes: dict
    location_nodes: dict
    no_exit: set


def load_dispatch_inputs(config, phase: str = "Phase 6") -> DispatchInputs:
    """Load the inputs a dispatch run needs from the Phase 2 through 5 outputs."""
    root = config.project_root
    geography = config.geography.resolved_outputs(root)
    demand_paths = config.demand.resolved_outputs(root)
    service_paths = config.service.resolved_outputs(root)
    operations_paths = config.operations.resolved_outputs(root)
    for required in (service_paths["assignment"], operations_paths["driver_config"], operations_paths["delivery_zones"]):
        if not required.is_file():
            raise ProjectError(f"{phase} requires {required}. Run Phases 3, 4, and 5 first.")

    graph = prepare_travel_graph(ox.load_graphml(geography["road_network"]), config.geography.fallback_speed_kph)
    table_started = time.perf_counter()
    times = NodeTimes.from_graph(graph)
    table_seconds = time.perf_counter() - table_started

    stores = [store for store in _read_stores(
        config.study_area.outputs.resolved(root)["stores_cleaned"], geography["store_snap"]
    ) if store["serves"]]
    store_nodes = {}
    for store in stores:
        node = coerce_node(graph, store["node_id"])
        if node is None:
            raise ProjectError(f"store node {store['node_id']} is not in the graph")
        store_nodes[store["store_id"]] = node

    households = read_households(demand_paths["households_csv"])
    snaps = snap_coordinates(
        graph,
        households["longitude"].astype(float).tolist(),
        households["latitude"].astype(float).tolist(),
        config.study_area.analysis_crs,
        config.geography.max_snap_meters,
    )
    household_nodes = {
        household_id: (coerce_node(graph, snap["node_id"]) if bool(snap["snapped"]) else None)
        for household_id, (_, snap) in zip(households["household_id"], snaps.iterrows(), strict=True)
    }
    zones = gpd.read_file(operations_paths["delivery_zones"])
    household_zone = _household_zones(households, zones)
    assignment = pd.read_csv(service_paths["assignment"], dtype={"household_id": str, "assigned_store_id": str})
    assigned = assignment[assignment["assignment_status"] == "assigned"]
    households_by_store = assigned.groupby("assigned_store_id").size().to_dict()
    household_store = dict(zip(assigned["household_id"], assigned["assigned_store_id"], strict=True))
    drivers = _read_drivers(operations_paths["driver_config"], config.operations.max_batch_orders)
    driver_nodes, home_nodes = _driver_nodes(drivers, store_nodes, graph, config)
    location_nodes = dict(store_nodes)
    for zone in zones.itertuples(index=False):
        location_nodes[zone.zone_id] = _anchor_node(zone, store_nodes, graph, config)

    no_exit = {
        node for node in set(household_nodes.values())
        if node is not None and not any(np.isfinite(times.time(node, store)) for store in store_nodes.values())
    }
    return DispatchInputs(
        graph=graph,
        times=times,
        table_seconds=table_seconds,
        stores=stores,
        store_nodes=store_nodes,
        households=households,
        household_nodes=household_nodes,
        household_zone=household_zone,
        zones=zones,
        households_by_store=households_by_store,
        household_store=household_store,
        drivers=drivers,
        driver_nodes=driver_nodes,
        home_nodes=home_nodes,
        location_nodes=location_nodes,
        no_exit=no_exit,
    )


def round_settings_from(config) -> RoundSettings:
    weights = config.dispatch.objective
    return RoundSettings(
        lookahead_minutes=config.dispatch.dispatch_lookahead_minutes,
        batch_window_minutes=config.dispatch.batch_ready_window_minutes,
        batch_candidate_limit=config.dispatch.batch_candidate_limit,
        max_batch_orders=config.operations.max_batch_orders,
        lateness_weight=weights.lateness_weight,
        unserved_penalty=weights.unserved_penalty_minutes,
        store_workload_weight=weights.store_workload_weight_minutes,
        balance_weight_per_hour=weights.workload_balance_weight_minutes_per_busy_hour,
        urgency_window_minutes=weights.urgency_window_minutes,
    )


def engine_settings_from(config, inputs: DispatchInputs, scenario: str) -> EngineSettings:
    weights = config.dispatch.objective
    return EngineSettings(
        epoch_minutes=config.dispatch.epoch_minutes,
        round_settings=round_settings_from(config),
        time_limit_seconds=config.dispatch.solver.time_limit_seconds,
        mip_rel_gap=config.dispatch.solver.mip_rel_gap,
        reposition_weight=weights.reposition_weight,
        reposition_horizon_minutes=config.dispatch.repositioning.horizon_minutes,
        reposition_max_minutes=config.dispatch.repositioning.max_minutes,
        rate_per_household_day=config.demand.scenario_value("mean_orders_per_scenario", scenario),
        households_by_store=inputs.households_by_store,
        hourly_weights=config.demand.hourly_arrival_weights,
        store_nodes=inputs.store_nodes,
        location_nodes=inputs.location_nodes,
    )


def orders_from_frame(frame: pd.DataFrame, scenario: str, inputs: DispatchInputs, config) -> list[OrderState]:
    """Convert one scenario's order rows to dispatch orders. Rows keep their Phase 4 store."""
    return _scenario_orders(
        frame,
        scenario,
        inputs.household_nodes,
        inputs.household_zone,
        inputs.store_nodes,
        inputs.no_exit,
        config.dispatch.delivery_target_minutes,
        config.dispatch.max_lateness_minutes,
        config.demand.orders.operating_day,
    )


def run_phase6(project_root: Path | None = None) -> dict[str, object]:
    """Replay every scenario, strategy, and dispatch method, check feasibility, and write outputs."""
    started = time.perf_counter()
    config = load_project(project_root)
    logger = configure_logging(config.project_root)
    root = config.project_root
    demand_paths = config.demand.resolved_outputs(root)
    outputs = config.dispatch.resolved_outputs(root)
    inputs = load_dispatch_inputs(config)
    times = inputs.times
    table_seconds = inputs.table_seconds
    stores = inputs.stores
    store_nodes = inputs.store_nodes
    zones = inputs.zones
    drivers = inputs.drivers
    driver_nodes = inputs.driver_nodes
    home_nodes = inputs.home_nodes
    base_orders = _read_orders(
        demand_paths["orders_csv"],
        config.dispatch.scenarios,
        inputs.household_nodes,
        inputs.household_zone,
        store_nodes,
        inputs.no_exit,
        config.dispatch.delivery_target_minutes,
        config.dispatch.max_lateness_minutes,
        config.demand.orders.operating_day,
    )
    weights = config.dispatch.objective
    driver_lookup = {driver.driver_id: driver for driver in drivers}
    runs = []
    for scenario in config.dispatch.scenarios:
        engine = engine_settings_from(config, inputs, scenario)
        for spec in _run_specs(scenario):
            orders = [dataclasses.replace(order) for order in base_orders[scenario]]
            output = run_dispatch(spec, orders, drivers, driver_nodes, home_nodes, times, engine)
            problems = check_run(output, times, driver_lookup, config.operations.max_batch_orders, store_nodes)
            if problems:
                raise ProjectError(f"{spec.run_id} is infeasible: {problems[:5]}")
            runs.append((output, engine))
            logger.info("Phase 6 run %s finished in %.2fs", spec.run_id, output.runtime_seconds)
    _repeat_check(runs, base_orders, drivers, driver_nodes, home_nodes, times, config.dispatch.map_scenario)

    order_rows = [row for output, _engine in runs for row in _order_rows(output)]
    trip_rows = [_round_trip(trip) for output, _engine in runs for trip in output.trips]
    leg_rows = [leg for output, _engine in runs for leg in output.legs]
    solver_rows = [row for output, _engine in runs for row in output.solver_rows]
    comparison = pd.DataFrame([_summary(output, weights) for output, _engine in runs])
    batching = _batching(comparison)
    _write(outputs["dispatch_results"], pd.DataFrame(order_rows))
    _write(outputs["driver_assignments"], pd.DataFrame(trip_rows))
    _write(outputs["delivery_routes"], pd.DataFrame(leg_rows))
    _write(outputs["solver_log"], pd.DataFrame(solver_rows))
    _write(outputs["dispatch_comparison"], comparison)
    _write(outputs["batching_results"], batching)
    map_legs = pd.DataFrame(leg_rows)
    map_legs = map_legs[map_legs["run_id"].isin(
        [f"{config.dispatch.map_scenario}-{strategy}-milp_batch" for strategy in STRATEGY_IDS]
    )]
    write_dispatch_map(
        map_legs,
        stores,
        zones,
        read_study_geometry(config.study_area.boundary_path),
        times,
        outputs["dispatch_map"],
        scenario=config.dispatch.map_scenario,
    )
    runtime = time.perf_counter() - started
    logger.info("Phase 6 runs=%s runtime=%.2fs", len(runs), runtime)
    solver_frame = pd.DataFrame(solver_rows)
    milp_rows = solver_frame[solver_frame["solver"] == "scipy_milp_highs"]
    gaps = pd.to_numeric(milp_rows["hungarian_check_gap"], errors="coerce").dropna()
    return {
        "runs": len(runs),
        "orders": int(sum(len(base_orders[scenario]) for scenario in config.dispatch.scenarios)),
        "milp_rounds": int(len(milp_rows)),
        "milp_rounds_optimal": int((milp_rows["status"] == "optimal").sum()),
        "max_hungarian_gap": float(gaps.max()) if not gaps.empty else None,
        "travel_table_seconds": round(table_seconds, 2),
        "runtime_seconds": round(runtime, 2),
    }


def _run_specs(scenario: str) -> list[RunSpec]:
    specs = []
    for strategy in STRATEGY_IDS:
        repositions = STRATEGY_RULES[strategy]["repositions_when_idle"]
        for method in METHODS:
            specs.append(RunSpec(f"{scenario}-{strategy}-{method}", scenario, strategy, method, repositions))
        if repositions:
            specs.append(
                RunSpec(f"{scenario}-{strategy}-milp_batch-no_reposition", scenario, strategy, "milp_batch", False)
            )
    return specs


def _household_zones(households: pd.DataFrame, zones: gpd.GeoDataFrame) -> dict[str, str]:
    by_group = {}
    for zone in zones.itertuples(index=False):
        for geoid in str(zone.block_group_geoids).split(";"):
            if geoid:
                by_group[geoid] = zone.zone_id
    result = {}
    for household_id, block_group in zip(households["household_id"], households["block_group"], strict=True):
        text = str(block_group)
        text = text[:-2] if text.endswith(".0") else text
        result[household_id] = by_group.get(text, "")
    return result


def _read_drivers(path: Path, max_batch: int) -> list[Driver]:
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    try:
        drivers = [Driver.from_dict(item) for item in loaded["drivers"]]
    except KeyError as exc:
        raise ProjectError(f"driver_config.yaml lacks {exc}. Re-run Phase 5.") from exc
    for driver in drivers:
        if driver.max_batch_orders != max_batch:
            raise ProjectError("driver_config.yaml max_batch_orders differs from operations.yaml. Re-run Phase 5.")
        if driver.state != "off_shift":
            raise ProjectError(f"{driver.driver_id} must start off shift")
    return drivers


def _driver_nodes(drivers, store_nodes, graph, config) -> tuple[dict, dict]:
    starts, homes = {}, {}
    for driver in drivers:
        if driver.home_id in store_nodes:
            homes[driver.driver_id] = store_nodes[driver.home_id]
        else:
            homes[driver.driver_id] = _snap_one(graph, driver.home_longitude, driver.home_latitude, config)
        if (driver.latitude, driver.longitude) == (driver.home_latitude, driver.home_longitude):
            starts[driver.driver_id] = homes[driver.driver_id]
        else:
            starts[driver.driver_id] = _snap_one(graph, driver.longitude, driver.latitude, config)
    return starts, homes


def _anchor_node(zone, store_nodes, graph, config):
    if zone.anchor_id in store_nodes:
        return store_nodes[zone.anchor_id]
    return _snap_one(graph, float(zone.anchor_longitude), float(zone.anchor_latitude), config)


def _snap_one(graph, longitude, latitude, config):
    snap = snap_coordinates(graph, [longitude], [latitude], config.study_area.analysis_crs, config.geography.max_snap_meters)
    if not bool(snap.loc[0, "snapped"]):
        raise ProjectError(f"location {latitude}, {longitude} is beyond the snap distance")
    return coerce_node(graph, snap.loc[0, "node_id"])


def read_order_frame(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(path, dtype={"order_id": str, "household_id": str, "assigned_store_id": str})
    if not frame["data_class"].eq("synthetic").all():
        raise ProjectError("Order rows must be labeled synthetic")
    frame["assigned_store_id"] = frame["assigned_store_id"].fillna("")
    return frame


def _read_orders(path, scenarios, household_nodes, household_zone, store_nodes, no_exit, target, max_late, operating_day) -> dict:
    frame = read_order_frame(path)
    return {
        scenario: _scenario_orders(
            frame, scenario, household_nodes, household_zone, store_nodes, no_exit, target, max_late, operating_day
        )
        for scenario in scenarios
    }


def _scenario_orders(frame, scenario, household_nodes, household_zone, store_nodes, no_exit, target, max_late, operating_day) -> list:
    subset = frame[frame["demand_scenario"] == scenario].sort_values("order_id")
    if subset.empty:
        raise ProjectError(f"no {scenario} orders. Run Phase 3 and Phase 4.")
    orders = []
    for row in subset.itertuples(index=False):
        stamp = pd.Timestamp(row.order_timestamp)
        if stamp.strftime("%Y-%m-%d") != operating_day:
            raise ProjectError(f"{row.order_id} is not on the operating day")
        created = stamp.hour * 60.0 + stamp.minute + stamp.second / 60.0
        ready = created + float(row.estimated_pick_time)
        store_id = row.assigned_store_id
        household_node = household_nodes.get(row.household_id)
        order = OrderState(
            order_id=row.order_id,
            household_id=row.household_id,
            store_id=store_id,
            store_node=store_nodes.get(store_id),
            household_node=household_node,
            zone_id=household_zone.get(row.household_id, ""),
            created=created,
            ready=ready,
            deadline=created + target,
            latest=created + target + max_late,
            basket_value=float(row.basket_value),
        )
        if row.assignment_status != "assigned" or store_id not in store_nodes or household_node is None:
            order.status = "unserved"
            order.unserved_reason = "no_store_assignment"
        elif household_node in no_exit:
            order.status = "unserved"
            order.unserved_reason = "no_return_path_from_household"
        orders.append(order)
    return orders


def _repeat_check(runs, base_orders, drivers, driver_nodes, home_nodes, times, scenario) -> None:
    for output, engine in runs:
        if output.spec.run_id != f"{scenario}-zone_based-milp_batch":
            continue
        orders = [dataclasses.replace(order) for order in base_orders[scenario]]
        again = run_dispatch(output.spec, orders, drivers, driver_nodes, home_nodes, times, engine)
        if [_round_trip(trip) for trip in again.trips] != [_round_trip(trip) for trip in output.trips]:
            raise ProjectError(f"{output.spec.run_id} changed when replayed with the same inputs")
        return
    raise ProjectError("the repeatability run was not found")


def _order_rows(output) -> list[dict]:
    spec = output.spec
    rows = []
    for order in output.orders:
        delivered = order.delivered_time
        rows.append(
            {
                "run_id": spec.run_id,
                "scenario": spec.scenario,
                "strategy_id": spec.strategy_id,
                "method": spec.method,
                "repositioning": spec.repositioning,
                "order_id": order.order_id,
                "household_id": order.household_id,
                "store_id": order.store_id,
                "zone_id": order.zone_id,
                "status": order.status,
                "unserved_reason": order.unserved_reason,
                "created_minute": round(order.created, 4),
                "ready_minute": round(order.ready, 4),
                "deadline_minute": round(order.deadline, 4),
                "latest_minute": round(order.latest, 4),
                "dispatch_minute": _round(order.dispatch_time),
                "pickup_minute": _round(order.pickup_time),
                "delivered_minute": _round(delivered),
                "delivery_minutes": "" if delivered is None else round(delivered - order.created, 4),
                "lateness_minutes": "" if delivered is None else round(max(0.0, delivered - order.deadline), 4),
                "on_time": "" if delivered is None else bool(delivered <= order.deadline + 1e-9),
                "driver_id": order.driver_id,
                "trip_id": order.trip_id,
                "batch_size": order.batch_size,
                "time_basis": TIME_BASIS,
                "data_class": "simulated_result",
            }
        )
    return rows


def _round_trip(trip: dict) -> dict:
    row = {key: (round(value, 4) if isinstance(value, float) else value) for key, value in trip.items()}
    row["data_class"] = "simulated_result"
    row["time_basis"] = TIME_BASIS
    return row


def _round(value):
    return "" if value is None else round(value, 4)


def _summary(output, weights) -> dict:
    spec = output.spec
    orders = output.orders
    delivered = [order for order in orders if order.status == "delivered"]
    reasons = {reason: sum(1 for order in orders if order.unserved_reason == reason) for reason in UNSERVED_REASONS}
    dispatchable = len(orders) - reasons["no_store_assignment"] - reasons["no_return_path_from_household"]
    durations = np.array([order.delivered_time - order.created for order in delivered]) if delivered else np.array([])
    lateness = np.array([max(0.0, order.delivered_time - order.deadline) for order in delivered]) if delivered else np.array([])
    on_time = int(sum(1 for order in delivered if order.delivered_time <= order.deadline + 1e-9))
    delivery_trips = [trip for trip in output.trips if trip["trip_type"] == "delivery"]
    reposition_trips = [trip for trip in output.trips if trip["trip_type"] == "reposition"]
    trip_minutes = float(sum(trip["driver_minutes"] for trip in delivery_trips))
    reposition_minutes = float(sum(trip["driver_minutes"] for trip in reposition_trips))
    lateness_total = float(lateness.sum()) if lateness.size else 0.0
    unserved_dispatchable = dispatchable - len(delivered)
    shift_minutes = float(sum((item.driver.shift_end_hour - item.driver.shift_start_hour) * 60 for item in output.drivers))
    solver_rows = output.solver_rows
    milp_rows = [row for row in solver_rows if row["solver"] == "scipy_milp_highs"]
    gaps = [row["hungarian_check_gap"] for row in milp_rows if row["hungarian_check_gap"] != ""]
    objective = (
        trip_minutes
        + weights.lateness_weight * lateness_total
        + weights.unserved_penalty_minutes * unserved_dispatchable
        + weights.reposition_weight * reposition_minutes
    )
    return {
        "run_id": spec.run_id,
        "scenario": spec.scenario,
        "strategy_id": spec.strategy_id,
        "method": spec.method,
        "batching": spec.batching,
        "repositioning": spec.repositioning,
        "orders_total": len(orders),
        "orders_dispatchable": dispatchable,
        "delivered": len(delivered),
        "unserved_total": len(orders) - len(delivered),
        **{f"unserved_{reason}": count for reason, count in reasons.items()},
        "on_time_delivered": on_time,
        "on_time_share_of_delivered": _ratio(on_time, len(delivered)),
        "on_time_share_of_dispatchable": _ratio(on_time, dispatchable),
        "mean_delivery_minutes": _stat(durations, np.mean),
        "p90_delivery_minutes": _stat(durations, lambda values: np.percentile(values, 90)),
        "mean_lateness_minutes": _stat(lateness, np.mean),
        "delivery_trips": len(delivery_trips),
        "batched_trips": sum(1 for trip in delivery_trips if trip["batch_size"] > 1),
        "orders_in_batches": sum(trip["batch_size"] for trip in delivery_trips if trip["batch_size"] > 1),
        "batch_size_2_trips": sum(1 for trip in delivery_trips if trip["batch_size"] == 2),
        "batch_size_3_trips": sum(1 for trip in delivery_trips if trip["batch_size"] == 3),
        "mean_orders_per_trip": _ratio(len(delivered), len(delivery_trips)),
        "driver_trip_minutes": round(trip_minutes, 2),
        "driver_wait_minutes_at_store": round(float(sum(trip["wait_minutes"] for trip in delivery_trips)), 2),
        "driver_minutes_per_delivered_order": _ratio(trip_minutes, len(delivered)),
        "reposition_trips": len(reposition_trips),
        "reposition_minutes": round(reposition_minutes, 2),
        "driver_shift_minutes": shift_minutes,
        "utilization_share": _ratio(trip_minutes + reposition_minutes, shift_minutes),
        "orders_per_driver_hour": _ratio(len(delivered), shift_minutes / 60.0),
        "objective_driver_minutes": round(trip_minutes, 4),
        "objective_lateness_minutes": round(lateness_total, 4),
        "objective_unserved_dispatchable_orders": unserved_dispatchable,
        "objective_reposition_minutes": round(reposition_minutes, 4),
        "objective_total_minutes": round(objective, 4),
        "rounds_solved": len(solver_rows),
        "rounds_optimal": sum(1 for row in milp_rows if row["status"] == "optimal"),
        "rounds_not_optimal": sum(1 for row in milp_rows if row["status"] != "optimal"),
        "solver_seconds": round(float(sum(row["solve_seconds"] for row in solver_rows)), 4),
        "max_hungarian_check_gap": max(gaps) if gaps else "",
        "runtime_seconds": round(output.runtime_seconds, 3),
        "feasibility_violations": 0,
        "data_class": "simulated_result",
    }


BATCH_METRICS = (
    "delivered",
    "unserved_total",
    "on_time_share_of_dispatchable",
    "mean_delivery_minutes",
    "p90_delivery_minutes",
    "mean_lateness_minutes",
    "delivery_trips",
    "batched_trips",
    "orders_in_batches",
    "batch_size_2_trips",
    "batch_size_3_trips",
    "driver_trip_minutes",
    "driver_minutes_per_delivered_order",
    "utilization_share",
    "objective_total_minutes",
)


def _batching(comparison: pd.DataFrame) -> pd.DataFrame:
    """Same scenario, strategy, and solver, with batching off and on."""
    rows = []
    reference = comparison[~((comparison["strategy_id"] == "dynamic_repositioning") & (~comparison["repositioning"]))]
    for (scenario, strategy), group in reference.groupby(["scenario", "strategy_id"], sort=False):
        single = group[group["method"] == "milp_single"]
        batch = group[group["method"] == "milp_batch"]
        if single.empty or batch.empty:
            continue
        for metric in BATCH_METRICS:
            left = single.iloc[0][metric]
            right = batch.iloc[0][metric]
            difference = ""
            if left != "" and right != "":
                difference = round(float(right) - float(left), 4)
            rows.append(
                {
                    "scenario": scenario,
                    "strategy_id": strategy,
                    "metric": metric,
                    "milp_single": left,
                    "milp_batch": right,
                    "batch_minus_single": difference,
                    "data_class": "simulated_result",
                }
            )
    return pd.DataFrame(rows)


def _ratio(numerator: float, denominator: float):
    return "" if not denominator else round(float(numerator) / float(denominator), 4)


def _stat(values: np.ndarray, function):
    return "" if values.size == 0 else round(float(function(values)), 4)


def _write(path: Path, frame: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False)


def main(argv: list[str] | None = None) -> None:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments:
        raise SystemExit(f"Unknown arguments: {arguments}")
    summary = run_phase6()
    print(f"Phase 6 runs: {summary['runs']} over {summary['orders']} scenario orders.")
    print(
        f"HiGHS rounds: {summary['milp_rounds']}, optimal: {summary['milp_rounds_optimal']}. "
        f"Largest Hungarian cross-check gap: {summary['max_hungarian_gap']}."
    )
    print(f"Travel-time table seconds: {summary['travel_table_seconds']}. Runtime seconds: {summary['runtime_seconds']}.")


if __name__ == "__main__":
    main()
