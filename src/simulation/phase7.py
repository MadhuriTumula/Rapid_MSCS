"""Run Phase 7: discrete-event simulation of fulfillment and delivery.

Execute from the repository root after Phases 3 through 6:

    .venv/bin/python -m simulation.phase7
    .venv/bin/python -m simulation.phase7 --scenarios medium --replications 3 --start-hour 16 --horizon-hours 4
"""

import argparse
import dataclasses
import math
import time
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from demand.orders import generate_orders, lognormal_mu_sigma
from demand.randomness import seeded_generator
from optimization.phase6 import engine_settings_from, load_dispatch_inputs, orders_from_frame, read_order_frame
from simulation.fulfillment import (
    BUSY_STATES,
    UNSERVED_REASONS,
    SimOrder,
    SimSettings,
    SimSpec,
    check_simulation,
    driver_state_minutes,
    simulate,
)
from utils.config import STRATEGY_IDS, load_project
from utils.exceptions import ProjectError
from utils.logging import configure_logging
from visualization.charts import write_grouped_bar_html

TIME_BASIS = "minutes_after_local_midnight"
DATA_CLASS = "simulated_result"
STRATEGY_COLORS = {"store_anchored": "#1f77b4", "zone_based": "#ff7f0e", "dynamic_repositioning": "#2ca02c"}
PERFORMANCE_METRICS = (
    "orders_received",
    "orders_completed",
    "orders_unserved",
    "completed_share_of_received",
    "sla_share_of_received",
    "sla_share_of_completed",
    "mean_order_wait_minutes",
    "p90_order_wait_minutes",
    "mean_picking_minutes",
    "mean_packing_minutes",
    "mean_staging_block_minutes",
    "mean_staged_dwell_minutes",
    "mean_driver_wait_minutes_per_trip",
    "mean_delivery_minutes",
    "p90_delivery_minutes",
    "mean_fulfillment_minutes",
    "p50_fulfillment_minutes",
    "p90_fulfillment_minutes",
    "p95_fulfillment_minutes",
    "driver_utilization_share",
    "driver_idle_minutes",
    "driver_overtime_minutes",
    "orders_per_driver_hour",
    "picker_utilization_share",
    "delivery_trips",
    "batched_trips",
    "reposition_trips",
    "delivered_after_latest",
    "driver_miles",
    "miles_per_completed_order",
)


def run_phase7(
    project_root: Path | None = None,
    *,
    scenarios: tuple[str, ...] | None = None,
    replications: int | None = None,
    start_hour: float | None = None,
    horizon_hours: float | None = None,
) -> dict[str, object]:
    """Simulate every scenario, strategy, and replication, check each run, and write outputs."""
    started = time.perf_counter()
    config = load_project(project_root)
    logger = configure_logging(config.project_root)
    sim = _with_overrides(config.simulation, scenarios, replications, start_hour, horizon_hours)
    root = config.project_root
    outputs = sim.resolved_outputs(root)
    inputs = load_dispatch_inputs(config, phase="Phase 7")
    times = inputs.times
    if sim.traffic_multiplier is not None:
        times = times.scaled(sim.traffic_multiplier)
    phase3_orders = read_order_frame(config.demand.resolved_outputs(root)["orders_csv"])
    max_batch = config.operations.max_batch_orders

    results = []
    repeat_inputs = None
    for scenario_index, scenario in enumerate(sim.scenarios):
        settings = SimSettings(
            engine=engine_settings_from(config, inputs, scenario),
            store_operations=sim.store_operations,
            start_minute=sim.start_minute,
            end_minute=sim.end_minute,
            sla_minutes=config.dispatch.delivery_target_minutes,
        )
        for replication in range(1, sim.replications + 1):
            frame, source, order_seed = _order_day(config, sim, inputs, phase3_orders, scenario, scenario_index, replication)
            base = [
                order for order in orders_from_frame(frame, scenario, inputs, config)
                if sim.start_minute - 1e-9 <= order.created < sim.end_minute - 1e-9
            ]
            durations, duration_seed = _durations(config, sim, base, scenario_index, replication)
            for strategy in STRATEGY_IDS:
                spec = SimSpec(
                    run_id=f"{scenario}-{strategy}-r{replication:02d}",
                    scenario=scenario,
                    strategy_id=strategy,
                    replication=replication,
                    method=sim.dispatch_method,
                    order_source=source,
                    order_seed=order_seed,
                    duration_seed=duration_seed,
                )
                orders = _sim_orders(base, durations)
                output = simulate(spec, orders, inputs.drivers, inputs.driver_nodes, inputs.home_nodes, times, settings)
                problems = check_simulation(output, max_batch)
                if problems:
                    raise ProjectError(f"{spec.run_id} broke a simulation rule: {problems[:5]}")
                results.append(output)
                if repeat_inputs is None and strategy == "zone_based":
                    repeat_inputs = (spec, base, durations, settings, output)
                logger.info("Phase 7 run %s finished in %.2fs", spec.run_id, output.runtime_seconds)
    _repeat_check(repeat_inputs, inputs, times, max_batch)

    summary = pd.DataFrame([_summary(output) for output in results])
    drivers = pd.DataFrame([row for output in results for row in _driver_rows(output)])
    stores = pd.DataFrame([row for output in results for row in _store_rows(output)])
    performance = _performance(summary)
    events = pd.DataFrame(
        [
            {**event, "scenario": output.spec.scenario, "strategy_id": output.spec.strategy_id,
             "replication": output.spec.replication, "time_basis": TIME_BASIS, "data_class": DATA_CLASS}
            for output in results
            if output.spec.replication <= sim.event_log_replications
            for event in output.events
        ]
    )
    _write(outputs["simulation_events"], events)
    _write(outputs["simulation_summary"], summary)
    _write(outputs["driver_utilization"], drivers)
    _write(outputs["store_workload"], stores)
    _write(outputs["strategy_performance"], performance)
    charts = _write_charts(summary, stores, outputs["charts_dir"], sim)
    runtime = time.perf_counter() - started
    logger.info("Phase 7 runs=%s runtime=%.2fs", len(results), runtime)
    return {
        "runs": len(results),
        "scenarios": sim.scenarios,
        "replications": sim.replications,
        "period": (sim.start_minute, sim.end_minute),
        "events_written": len(events),
        "rounds": int(summary["dispatch_rounds"].sum()),
        "rounds_optimal": int(summary["rounds_optimal"].sum()),
        "rounds_not_optimal": int(summary["rounds_not_optimal"].sum()),
        "charts": [str(path) for path in charts],
        "runtime_seconds": round(runtime, 2),
    }


def _with_overrides(sim, scenarios, replications, start_hour, horizon_hours):
    changes = {}
    if scenarios is not None:
        unknown = [name for name in scenarios if name not in ("low", "medium", "high")]
        if unknown or not scenarios:
            raise ProjectError(f"unknown scenarios {unknown}")
        changes["scenarios"] = tuple(name for name in ("low", "medium", "high") if name in scenarios)
    if replications is not None:
        if not 1 <= replications <= 100:
            raise ProjectError("replications must be from 1 through 100")
        changes["replications"] = replications
        changes["event_log_replications"] = min(sim.event_log_replications, replications)
    if start_hour is not None:
        changes["start_hour"] = float(start_hour)
    if horizon_hours is not None:
        changes["horizon_hours"] = float(horizon_hours)
    updated = dataclasses.replace(sim, **changes)
    if not 0 <= updated.start_hour < 24 or updated.horizon_hours <= 0 or updated.start_hour + updated.horizon_hours > 24:
        raise ProjectError("the simulation period must lie inside the 24-hour operating day")
    return updated


def _order_day(config, sim, inputs, phase3_orders, scenario, scenario_index, replication):
    if replication == 1 or sim.replication_policy == "fixed_orders":
        offset = config.demand.order_seed_offset(scenario)
        return phase3_orders, "phase3_orders_file", f"{config.demand.random_seed}/{offset}"
    offset = sim.replication_orders_offset + 10 * replication + scenario_index
    demand = config.demand
    frame = generate_orders(
        inputs.households,
        scenario=scenario,
        mean_orders=demand.scenario_value("mean_orders_per_scenario", scenario),
        item_mean=demand.scenario_value("item_count", scenario),
        basket_mean=demand.scenario_value("basket_value_usd", scenario),
        basket_cv=demand.orders.basket_cv,
        pick_base_minutes=demand.orders.pick_base_minutes,
        pick_minutes_per_item=demand.orders.pick_minutes_per_item,
        hourly_weights=demand.hourly_arrival_weights,
        operating_day=demand.orders.operating_day,
        timestamp_basis=demand.orders.timestamp_basis,
        peak_hours=demand.orders.peak_hours,
        priority_peak=demand.orders.priority_peak,
        priority_standard=demand.orders.priority_standard,
        random_seed=sim.random_seed,
        seed_offset=offset,
    )
    frame["assigned_store_id"] = frame["household_id"].map(inputs.household_store).fillna("")
    frame["assignment_status"] = np.where(frame["assigned_store_id"] != "", "assigned", "unassigned")
    return frame, "phase3_generator_redraw", f"{sim.random_seed}/{offset}"


def _durations(config, sim, base, scenario_index, replication):
    ops = sim.store_operations
    offset = sim.replication_durations_offset + 10 * replication + scenario_index
    generator = seeded_generator(sim.random_seed, offset)
    durations = {}
    for order in sorted(base, key=lambda item: item.order_id):
        estimate = order.ready - order.created
        durations[order.order_id] = (
            estimate,
            _lognormal(generator, estimate, ops.pick_time_cv),
            _lognormal(generator, ops.pack_minutes_mean, ops.pack_minutes_cv),
        )
    return durations, f"{sim.random_seed}/{offset}"


def _lognormal(generator, mean: float, cv: float) -> float:
    if cv == 0:
        return float(mean)
    mu, sigma = lognormal_mu_sigma(mean, cv)
    return float(generator.lognormal(mu, sigma))


def _sim_orders(base, durations) -> list[SimOrder]:
    orders = []
    for order in base:
        estimate, pick, pack = durations[order.order_id]
        orders.append(SimOrder(state=dataclasses.replace(order), estimated_pick=estimate, pick_minutes=pick, pack_minutes=pack))
    return orders


def _repeat_check(repeat_inputs, inputs, times, max_batch) -> None:
    if repeat_inputs is None:
        raise ProjectError("the repeatability run was not found")
    spec, base, durations, settings, first = repeat_inputs
    again = simulate(spec, _sim_orders(base, durations), inputs.drivers, inputs.driver_nodes, inputs.home_nodes, times, settings)
    if check_simulation(again, max_batch) or again.events != first.events:
        raise ProjectError(f"{spec.run_id} changed when run again with the same seeds")


def _summary(output) -> dict:
    spec = output.spec
    settings = output.settings
    orders = output.orders
    delivered = [order for order in orders if order.phase == "delivered"]
    picked = [order for order in orders if "pick_started" in order.times]
    staged = [order for order in orders if "staged" in order.times]
    collected = [order for order in orders if "collected" in order.times]
    reasons = {reason: sum(1 for order in orders if order.reason == reason) for reason in UNSERVED_REASONS}
    fulfillment = np.array([order.times["delivered"] - order.times["order_arrival"] for order in delivered])
    delivery = np.array([order.times["delivered"] - order.times["collected"] for order in delivered])
    waits = np.array([order.times["pick_started"] - order.times["order_arrival"] for order in picked])
    on_time = int(np.sum(fulfillment <= settings.sla_minutes + 1e-9)) if fulfillment.size else 0
    late = sum(1 for order in delivered if order.times["delivered"] > order.state.latest + 1e-9)
    shift_minutes = sum(max(0.0, record.shift_end - record.shift_start) for record in output.drivers)
    driver_rows = _driver_rows(output)
    busy = sum(row["busy_minutes"] for row in driver_rows)
    on_shift = sum(row["on_shift_minutes"] for row in driver_rows)
    idle = sum(row["idle_minutes"] for row in driver_rows)
    overtime = sum(row["overtime_minutes"] for row in driver_rows)
    store_rows = _store_rows(output)
    capacity = sum(row["picker_capacity_minutes"] for row in store_rows)
    picker_busy = sum(row["picker_busy_minutes"] for row in store_rows)
    trips = output.trips
    driver_wait = sum(record.wait_minutes for record in output.drivers)
    packing = sum(order.times["pack_completed"] - order.times["pack_started"] for order in staged)
    return {
        "run_id": spec.run_id,
        "scenario": spec.scenario,
        "strategy_id": spec.strategy_id,
        "replication": spec.replication,
        "dispatch_method": spec.method,
        "order_source": spec.order_source,
        "order_seed": spec.order_seed,
        "duration_seed": spec.duration_seed,
        "period_start_minute": settings.start_minute,
        "period_end_minute": settings.end_minute,
        "orders_received": len(orders),
        "orders_completed": len(delivered),
        "orders_unserved": len(orders) - len(delivered),
        **{f"unserved_{reason}": count for reason, count in reasons.items()},
        "completed_share_of_received": _ratio(len(delivered), len(orders)),
        "sla_target_minutes": settings.sla_minutes,
        "orders_within_sla": on_time,
        "sla_share_of_received": _ratio(on_time, len(orders)),
        "sla_share_of_completed": _ratio(on_time, len(delivered)),
        "delivered_after_latest": late,
        "mean_order_wait_minutes": _stat(waits, np.mean),
        "p90_order_wait_minutes": _stat(waits, lambda values: np.percentile(values, 90)),
        "mean_picking_minutes": _stat(np.array([order.times["pick_completed"] - order.times["pick_started"] for order in staged]), np.mean),
        "mean_packing_minutes": _stat(np.array([order.times["pack_completed"] - order.times["pack_started"] for order in staged]), np.mean),
        "mean_staging_block_minutes": _stat(np.array([order.times["staged"] - order.times["pack_completed"] for order in staged]), np.mean),
        "mean_staged_dwell_minutes": _stat(np.array([order.times["collected"] - order.times["staged"] for order in collected]), np.mean),
        "mean_driver_wait_minutes_per_trip": _ratio(driver_wait, trips),
        "mean_delivery_minutes": _stat(delivery, np.mean),
        "p90_delivery_minutes": _stat(delivery, lambda values: np.percentile(values, 90)),
        "mean_fulfillment_minutes": _stat(fulfillment, np.mean),
        "p50_fulfillment_minutes": _stat(fulfillment, lambda values: np.percentile(values, 50)),
        "p90_fulfillment_minutes": _stat(fulfillment, lambda values: np.percentile(values, 90)),
        "p95_fulfillment_minutes": _stat(fulfillment, lambda values: np.percentile(values, 95)),
        "max_fulfillment_minutes": _stat(fulfillment, np.max),
        "driver_scheduled_minutes": round(shift_minutes, 2),
        "driver_on_shift_minutes": round(on_shift, 2),
        "driver_busy_minutes": round(busy, 2),
        "driver_utilization_share": _ratio(busy, on_shift),
        "driver_idle_minutes": round(idle, 2),
        "driver_overtime_minutes": round(overtime, 2),
        "driver_wait_minutes_at_store": round(driver_wait, 2),
        "orders_per_driver_hour": _ratio(len(delivered), shift_minutes / 60.0),
        "picker_capacity_minutes": round(capacity, 2),
        "picker_busy_minutes": round(picker_busy, 2),
        "picker_utilization_share": _ratio(picker_busy, capacity),
        "picker_minutes_after_close": round(sum(row["picker_minutes_after_close"] for row in store_rows), 4),
        "packing_minutes": round(packing, 4),
        "driver_miles": round(sum(record.miles for record in output.drivers), 4),
        "to_store_miles": round(sum(record.to_store_miles for record in output.drivers), 4),
        "delivery_miles": round(sum(record.delivery_miles for record in output.drivers), 4),
        "return_miles": round(sum(record.return_miles for record in output.drivers), 4),
        "reposition_miles": round(sum(record.reposition_miles for record in output.drivers), 4),
        "miles_per_completed_order": _ratio(sum(record.miles for record in output.drivers), len(delivered)),
        "vehicles_used": sum(1 for record in output.drivers if record.started_at is not None),
        "basket_value_received_usd": _basket_total(orders),
        "basket_value_delivered_usd": _basket_total(delivered),
        "delivery_trips": trips,
        "batched_trips": output.batched_trips,
        "reposition_trips": output.reposition_trips,
        "dispatch_rounds": output.rounds,
        "rounds_optimal": output.rounds_optimal,
        "rounds_not_optimal": output.rounds_not_optimal,
        "solver_seconds": round(output.solver_seconds, 4),
        "runtime_seconds": round(output.runtime_seconds, 3),
        "events": len(output.events),
        "rule_violations": 0,
        "time_basis": TIME_BASIS,
        "data_class": DATA_CLASS,
    }


def _driver_rows(output) -> list[dict]:
    spec = output.spec
    end = max([output.settings.end_minute] + [record.ended_at or 0.0 for record in output.drivers])
    rows = []
    for record in output.drivers:
        minutes = driver_state_minutes(record, end)
        busy = sum(minutes.get(state, 0.0) for state in BUSY_STATES)
        idle = minutes.get("available", 0.0)
        on_shift = busy + idle
        overtime = 0.0 if record.ended_at is None else max(0.0, record.ended_at - record.shift_end)
        rows.append(
            {
                "run_id": spec.run_id,
                "scenario": spec.scenario,
                "strategy_id": spec.strategy_id,
                "replication": spec.replication,
                "driver_id": record.driver.driver_id,
                "home_id": record.driver.home_id,
                "zone_id": record.driver.zone_id,
                "shift_start_minute": record.shift_start,
                "shift_end_minute": record.shift_end,
                "shift_completed_minute": "" if record.ended_at is None else round(record.ended_at, 4),
                "scheduled_minutes": round(max(0.0, record.shift_end - record.shift_start), 4),
                "on_shift_minutes": round(on_shift, 4),
                "to_store_minutes": round(minutes.get("assigned", 0.0), 4),
                "waiting_at_store_minutes": round(minutes.get("waiting_for_order_readiness", 0.0), 4),
                "delivering_minutes": round(minutes.get("delivering", 0.0), 4),
                "returning_minutes": round(minutes.get("returning", 0.0), 4),
                "repositioning_minutes": round(minutes.get("repositioning", 0.0), 4),
                "busy_minutes": round(busy, 4),
                "idle_minutes": round(idle, 4),
                "overtime_minutes": round(overtime, 4),
                "utilization_share": _ratio(busy, on_shift),
                "trips": record.trips,
                "orders_delivered": record.orders,
                "miles": round(record.miles, 4),
                "to_store_miles": round(record.to_store_miles, 4),
                "delivery_miles": round(record.delivery_miles, 4),
                "return_miles": round(record.return_miles, 4),
                "reposition_miles": round(record.reposition_miles, 4),
                "orders_per_on_shift_hour": _ratio(record.orders, on_shift / 60.0),
                "data_class": DATA_CLASS,
            }
        )
    return rows


def _store_rows(output) -> list[dict]:
    spec = output.spec
    ops = output.settings.store_operations
    start = max(ops.picker_start_hour * 60.0, output.settings.start_minute)
    end = min(ops.picker_end_hour * 60.0, output.settings.end_minute)
    open_minutes = max(0.0, end - start)
    rows = []
    for store_id, store in sorted(output.stores.items()):
        orders = [order for order in output.orders if order.state.store_id == store_id]
        waits = np.array([order.times["pick_started"] - order.times["order_arrival"] for order in orders if "pick_started" in order.times])
        dwell = np.array([order.times["collected"] - order.times["staged"] for order in orders if "collected" in order.times])
        capacity = ops.pickers_per_store * open_minutes
        rows.append(
            {
                "run_id": spec.run_id,
                "scenario": spec.scenario,
                "strategy_id": spec.strategy_id,
                "replication": spec.replication,
                "store_id": store_id,
                "pickers": ops.pickers_per_store,
                "staging_slots": ops.staging_slots_per_store,
                "orders_assigned": store.orders_assigned,
                "orders_picked": store.orders_picked,
                "orders_delivered": sum(1 for order in orders if order.phase == "delivered"),
                "orders_unserved": sum(1 for order in orders if order.phase == "unserved" and order.reason not in {"no_store_assignment", "no_return_path_from_household"}),
                "picker_capacity_minutes": round(capacity, 4),
                "picker_busy_minutes": round(store.picker_busy_minutes, 4),
                "picker_utilization_share": _ratio(store.picker_busy_minutes, capacity),
                "picker_minutes_after_close": round(store.picker_minutes_after_close, 4),
                "staging_blocked_minutes": round(store.staging_blocked_minutes, 4),
                "max_pick_queue": store.max_pick_queue,
                "max_staged_orders": store.max_staged,
                "mean_order_wait_minutes": _stat(waits, np.mean),
                "p90_order_wait_minutes": _stat(waits, lambda values: np.percentile(values, 90)),
                "max_order_wait_minutes": _stat(waits, np.max),
                "mean_staged_dwell_minutes": _stat(dwell, np.mean),
                "data_class": DATA_CLASS,
            }
        )
    return rows


def _performance(summary: pd.DataFrame) -> pd.DataFrame:
    """Mean and 95 percent t interval across replications, with paired differences from store-anchored."""
    rows = []
    for scenario, group in summary.groupby("scenario", sort=False):
        baseline = group[group["strategy_id"] == "store_anchored"].set_index("replication")
        for strategy in STRATEGY_IDS:
            subset = group[group["strategy_id"] == strategy].set_index("replication")
            for metric in PERFORMANCE_METRICS:
                values = pd.to_numeric(subset[metric], errors="coerce").dropna()
                low, high = _interval(values.to_numpy())
                row = {
                    "scenario": scenario,
                    "strategy_id": strategy,
                    "metric": metric,
                    "replications": int(values.size),
                    "mean": _stat(values.to_numpy(), np.mean),
                    "std": _stat(values.to_numpy(), lambda array: np.std(array, ddof=1)) if values.size > 1 else "",
                    "ci95_low": low,
                    "ci95_high": high,
                    "min": _stat(values.to_numpy(), np.min),
                    "max": _stat(values.to_numpy(), np.max),
                }
                if strategy != "store_anchored":
                    other = pd.to_numeric(baseline[metric], errors="coerce")
                    paired = (values - other.reindex(values.index)).dropna()
                    diff_low, diff_high = _interval(paired.to_numpy())
                    row.update(
                        {
                            "paired_diff_vs_store_anchored_mean": _stat(paired.to_numpy(), np.mean),
                            "paired_diff_ci95_low": diff_low,
                            "paired_diff_ci95_high": diff_high,
                        }
                    )
                else:
                    row.update({"paired_diff_vs_store_anchored_mean": "", "paired_diff_ci95_low": "", "paired_diff_ci95_high": ""})
                row["data_class"] = DATA_CLASS
                rows.append(row)
    return pd.DataFrame(rows)


def _interval(values: np.ndarray):
    if values.size < 2:
        return "", ""
    mean = float(np.mean(values))
    spread = float(np.std(values, ddof=1))
    if spread == 0:
        return round(mean, 4), round(mean, 4)
    half = float(stats.t.ppf(0.975, values.size - 1)) * spread / math.sqrt(values.size)
    return round(mean - half, 4), round(mean + half, 4)


def _write_charts(summary: pd.DataFrame, stores: pd.DataFrame, charts_dir: Path, sim) -> list[Path]:
    note = (
        f"Simulation estimates from {sim.replications} replications per scenario with recorded seeds. "
        "Store staffing, packing, and staging are assumed inputs. These are not operational measurements."
    )
    scenarios = list(sim.scenarios)
    means = summary.groupby(["scenario", "strategy_id"]).mean(numeric_only=True)

    def series(metric):
        return [
            (strategy, [float(means.loc[(scenario, strategy), metric]) for scenario in scenarios], color)
            for strategy, color in STRATEGY_COLORS.items()
        ]

    paths = []
    specs = [
        ("simulation_sla_share_chart.html", "Share of received orders delivered within the SLA", "sla_share_of_received", "Share of received orders"),
        ("simulation_p90_fulfillment_chart.html", "90th percentile fulfillment time", "p90_fulfillment_minutes", "Minutes from order to delivery"),
        ("simulation_driver_utilization_chart.html", "Driver utilization", "driver_utilization_share", "Busy share of on-shift time"),
        ("simulation_orders_per_driver_hour_chart.html", "Orders per scheduled driver-hour", "orders_per_driver_hour", "Orders"),
    ]
    for file_name, title, metric, label in specs:
        path = charts_dir / file_name
        write_grouped_bar_html(path, title=title, categories=scenarios, series=series(metric), y_label=label, note=note)
        paths.append(path)
    store_means = stores.groupby(["scenario", "store_id"])["picker_utilization_share"].mean()
    store_ids = sorted(stores["store_id"].unique())
    palette = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd", "#8c564b"]
    path = charts_dir / "simulation_picker_utilization_chart.html"
    write_grouped_bar_html(
        path,
        title="Picker utilization by store",
        categories=scenarios,
        series=[
            (store_id, [float(store_means.loc[(scenario, store_id)]) for scenario in scenarios], palette[index % len(palette)])
            for index, store_id in enumerate(store_ids)
        ],
        y_label="Busy share of picker capacity",
        note=note + " Averaged over the three strategies, which share the same orders and durations.",
    )
    paths.append(path)
    components = [
        ("order wait", "mean_order_wait_minutes"),
        ("picking", "mean_picking_minutes"),
        ("packing", "mean_packing_minutes"),
        ("staging block", "mean_staging_block_minutes"),
        ("staged dwell", "mean_staged_dwell_minutes"),
        ("delivery", "mean_delivery_minutes"),
    ]
    for scenario in scenarios:
        path = charts_dir / f"simulation_time_breakdown_{scenario}_chart.html"
        write_grouped_bar_html(
            path,
            title=f"Where order time goes, {scenario} demand",
            categories=[name for name, _metric in components],
            series=[
                (strategy, [float(means.loc[(scenario, strategy), metric]) for _name, metric in components], color)
                for strategy, color in STRATEGY_COLORS.items()
            ],
            y_label="Mean minutes per order",
            note=note,
        )
        paths.append(path)
    return paths


def _basket_total(orders) -> float:
    if any(order.state.basket_value is None for order in orders):
        raise ProjectError("every simulated order needs its synthetic basket value")
    return round(sum(order.state.basket_value for order in orders), 2)


def _ratio(numerator: float, denominator: float):
    return "" if not denominator else round(float(numerator) / float(denominator), 4)


def _stat(values: np.ndarray, function):
    return "" if values.size == 0 else round(float(function(values)), 4)


def _write(path: Path, frame: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Phase 7 discrete-event simulation")
    parser.add_argument("--scenarios", help="comma-separated subset of low,medium,high")
    parser.add_argument("--replications", type=int)
    parser.add_argument("--start-hour", type=float)
    parser.add_argument("--horizon-hours", type=float)
    arguments = parser.parse_args(argv)
    scenarios = None if arguments.scenarios is None else tuple(item.strip() for item in arguments.scenarios.split(","))
    summary = run_phase7(
        scenarios=scenarios,
        replications=arguments.replications,
        start_hour=arguments.start_hour,
        horizon_hours=arguments.horizon_hours,
    )
    start, end = summary["period"]
    print(f"Phase 7 runs: {summary['runs']} ({', '.join(summary['scenarios'])}; {summary['replications']} replications).")
    print(f"Period: minute {start:g} to {end:g}. Event rows written: {summary['events_written']}.")
    print(
        f"Dispatch rounds: {summary['rounds']}, optimal: {summary['rounds_optimal']}, "
        f"not optimal: {summary['rounds_not_optimal']}. Runtime seconds: {summary['runtime_seconds']}."
    )


if __name__ == "__main__":
    main()
