"""Run Phase 10: one-at-a-time sensitivity and a staffing search.

Execute from the repository root after Phase 8:

    .venv/bin/python -m evaluation.phase10

Simulated levels reuse the Phase 7 model. Cost levels reprice the baseline
replications. The travel-time threshold uses the Phase 4 coverage table.
"""

import dataclasses
import time
from pathlib import Path

import numpy as np
import pandas as pd

from demand.orders import generate_orders
from economics.cost_model import run_cost
from evaluation.sensitivity import aggregate, rank_impacts, select_optimization
from optimization.phase6 import _driver_nodes, engine_settings_from, orders_from_frame
from simulation.fulfillment import check_simulation, simulate
from simulation.phase7 import _durations, _sim_orders, _summary
from simulation.roster import build_roster
from utils.config import STRATEGY_IDS, load_project
from utils.exceptions import ProjectError
from utils.logging import configure_logging
from visualization.charts import write_chart_page

COLORS = {"store_anchored": "#1f77b4", "zone_based": "#ff7f0e", "dynamic_repositioning": "#2ca02c"}
LABELS = {
    "store_anchored": "Store-anchored",
    "zone_based": "Zone-based",
    "dynamic_repositioning": "Dynamic repositioning",
}


def run_phase10(project_root: Path | None = None) -> dict[str, object]:
    """Run the configured experiments and write the four outputs."""
    started = time.perf_counter()
    config = load_project(project_root)
    logger = configure_logging(config.project_root)
    from optimization.phase6 import load_dispatch_inputs

    experiments = config.experiments
    inputs = load_dispatch_inputs(config, phase="Phase 10")
    if len(inputs.store_nodes) != int(experiments.factors["number_of_stores"].baseline_value):
        raise ProjectError("number_of_stores baseline must equal the count of snapped stores; no store is invented")
    coverage = _read_coverage(config)
    scenario = experiments.scenario
    days = {
        replication: _draw(config, inputs, replication, _mean_orders(config), _weights(config, "baseline"), experiments.order_offset, experiments.duration_offset)
        for replication in range(1, experiments.replications + 1)
    }
    logger.info("Phase 10 baseline days drawn: %s", len(days))
    baseline = _simulate_case(
        config, inputs, days, scenario, kept=_stores(inputs, len(inputs.store_nodes)), drivers=config.operations.driver_count,
        pickers=config.simulation.store_operations.pickers_per_store, pick_scale=1.0, traffic=1.0,
        batch=config.operations.max_batch_orders, reposition_minutes=config.dispatch.epoch_minutes,
        staging=config.simulation.store_operations.staging_slots_per_store, costs=config.costs, coverage_share=_share(coverage, config.service.assignment_threshold_minutes),
    )
    observations = []
    for factor in experiments.factors.values():
        level_started = time.perf_counter()
        for level, value in factor.levels.items():
            same = _same(value, factor.baseline_value)
            if factor.method == "repriced":
                rows = _reprice(baseline, config.costs, factor.name, float(value))
            elif factor.method == "coverage":
                rows = _threshold_rows(baseline, coverage, factor, level, value)
            elif same:
                rows = baseline
            else:
                rows = _variant(config, inputs, days, coverage, factor, value)
            observations.extend(_label(rows, factor, level, value))
        logger.info("Phase 10 factor %s finished in %.1fs", factor.name, time.perf_counter() - level_started)
    observed = pd.DataFrame(observations)
    results = aggregate(observed, config.costs)
    search = _optimization(config, inputs, coverage)
    impacts = pd.concat(
        [rank_impacts(results, "sla_share_of_received"), rank_impacts(results, "cost_per_completed_order_usd")],
        ignore_index=True,
    )
    outputs = experiments.resolved_outputs(config.project_root)
    for path in outputs.values():
        path.parent.mkdir(parents=True, exist_ok=True)
    results.to_csv(outputs["sensitivity_results"], index=False)
    search.to_csv(outputs["optimization_results"], index=False)
    write_chart_page(outputs["sensitivity_charts"], title="Sensitivity and staffing search", charts=_charts(impacts, search, experiments))
    runtime = time.perf_counter() - started
    _write_summary(outputs["experiment_summary"], config, results, impacts, search, observed, runtime)
    logger.info("Phase 10 runtime=%.1fs", runtime)
    return {
        "observations": len(observed),
        "factors": tuple(experiments.factors),
        "replications": experiments.replications,
        "rounds_not_optimal": int(pd.to_numeric(observed["rounds_not_optimal"], errors="coerce").sum()),
        "outputs": {key: str(path) for key, path in outputs.items()},
        "runtime_seconds": round(runtime, 2),
    }


def _variant(config, inputs, days, coverage, factor, value):
    experiments = config.experiments
    scenario = experiments.scenario
    kept = _stores(inputs, len(inputs.store_nodes))
    drivers = config.operations.driver_count
    pickers = config.simulation.store_operations.pickers_per_store
    pick_scale = 1.0
    traffic = 1.0
    batch = config.operations.max_batch_orders
    reposition = config.dispatch.epoch_minutes
    staging = config.simulation.store_operations.staging_slots_per_store
    order_days = days
    if factor.name == "daily_order_volume":
        order_days = {
            replication: _draw(config, inputs, replication, float(value), _weights(config, "baseline"), experiments.order_offset, experiments.duration_offset)
            for replication in days
        }
    elif factor.name == "hourly_demand_distribution":
        order_days = {
            replication: _draw(config, inputs, replication, _mean_orders(config), _weights(config, str(value)), experiments.order_offset, experiments.duration_offset)
            for replication in days
        }
    elif factor.name == "number_of_stores":
        kept = _stores(inputs, int(value))
    elif factor.name == "number_of_drivers":
        drivers = int(value)
    elif factor.name == "picking_capacity":
        pickers = int(value)
    elif factor.name == "picking_time":
        pick_scale = float(value)
    elif factor.name == "traffic_multiplier":
        traffic = float(value)
    elif factor.name == "batch_size":
        batch = int(value)
    elif factor.name == "driver_repositioning_frequency":
        reposition = float(value)
    elif factor.name == "store_capacity":
        staging = int(value)
    else:
        raise ProjectError(f"no simulation is defined for {factor.name}")
    return _simulate_case(
        config, inputs, order_days, scenario, kept, drivers, pickers, pick_scale, traffic, batch, reposition, staging, config.costs,
        _share(coverage, config.service.assignment_threshold_minutes),
    )


def _simulate_case(config, inputs, days, scenario, kept, drivers, pickers, pick_scale, traffic, batch, reposition_minutes, staging, costs, coverage_share):
    engine = _engine(config, inputs, scenario, kept, batch, reposition_minutes)
    times = inputs.times if traffic == 1 else inputs.times.scaled(traffic)
    ops = dataclasses.replace(config.simulation.store_operations, pickers_per_store=pickers, staging_slots_per_store=staging)
    fleet, nodes, homes = _fleet(config, inputs, kept, drivers, batch)
    settings_base = _settings(config, engine, ops)
    rows = []
    for replication, (base, durations) in days.items():
        scaled = durations if pick_scale == 1 else {key: (estimate * pick_scale, pick * pick_scale, pack) for key, (estimate, pick, pack) in durations.items()}
        for strategy in STRATEGY_IDS:
            orders = _limit_stores(_sim_orders(base, scaled), kept)
            spec = _spec(scenario, strategy, replication, pick_scale, traffic, batch)
            output = simulate(spec, orders, fleet, nodes, homes, times, settings_base)
            problems = check_simulation(output, batch)
            if problems:
                raise ProjectError(f"{spec.run_id} broke a simulation rule: {problems[:5]}")
            rows.append(_priced(_summary(output), costs, coverage_share))
    return rows


def _optimization(config, inputs, coverage):
    experiments = config.experiments
    plan = experiments.optimization
    days = {
        replication: _draw(
            config, inputs, replication, _mean_orders(config), _weights(config, "baseline"),
            experiments.optimization_order_offset, experiments.optimization_duration_offset,
        )
        for replication in range(1, experiments.replications + 1)
    }
    kept = _stores(inputs, len(inputs.store_nodes))
    share = _share(coverage, config.service.assignment_threshold_minutes)
    rows = []
    baseline_pickers = int(config.experiments.factors["picking_capacity"].baseline_value)
    baseline_drivers = int(config.experiments.factors["number_of_drivers"].baseline_value)
    for pickers in plan.pickers_per_store:
        for drivers in plan.driver_count:
            simulated = _simulate_case(
                config, inputs, days, experiments.scenario, kept, drivers, pickers, 1.0, 1.0,
                config.operations.max_batch_orders, config.dispatch.epoch_minutes,
                config.simulation.store_operations.staging_slots_per_store, config.costs, share,
            )
            for row in simulated:
                row["pickers_per_store"] = pickers
                row["driver_count"] = drivers
                row["is_baseline"] = pickers == baseline_pickers and drivers == baseline_drivers
                rows.append(row)
    return select_optimization(_optimization_means(pd.DataFrame(rows), config.costs), plan.sla_share_rule)


def _optimization_means(frame, costs):
    rows = []
    for (pickers, drivers, strategy), group in frame.groupby(["pickers_per_store", "driver_count", "strategy_id"], sort=False):
        sla = pd.to_numeric(group["sla_share_of_received"], errors="coerce").dropna()
        cost = pd.to_numeric(group["cost_per_completed_order_usd"], errors="coerce").dropna()
        low, high = _ci(sla)
        cost_low, cost_high = _ci(cost)
        rows.append(
            {
                "pickers_per_store": int(pickers),
                "driver_count": int(drivers),
                "strategy_id": strategy,
                "replications": int(group["replication"].nunique()),
                "is_baseline": bool(group["is_baseline"].iloc[0]),
                "sla_share_of_received": round(float(sla.mean()), 4),
                "sla_ci95_low": low,
                "sla_ci95_high": high,
                "orders_completed": round(float(pd.to_numeric(group["orders_completed"]).mean()), 4),
                "picker_utilization_share": round(float(pd.to_numeric(group["picker_utilization_share"]).mean()), 4),
                "driver_utilization_share": round(float(pd.to_numeric(group["driver_utilization_share"]).mean()), 4),
                "cost_per_completed_order_usd": round(float(cost.mean()), 4),
                "cost_ci95_low": cost_low,
                "cost_ci95_high": cost_high,
                "total_operating_cost_usd": round(float(pd.to_numeric(group["total_operating_cost_usd"]).mean()), 4),
                "break_even_completed_orders_per_day": _break_even_value(group, costs),
                "solver_seconds_mean": round(float(pd.to_numeric(group["solver_seconds"]).mean()), 4),
                "rounds": int(pd.to_numeric(group["rounds"]).sum()),
                "rounds_not_optimal": int(pd.to_numeric(group["rounds_not_optimal"]).sum()),
                "runtime_seconds": round(float(pd.to_numeric(group["runtime_seconds"]).sum()), 2),
                "data_class": "simulated_result",
            }
        )
    return pd.DataFrame(rows)


def _reprice(baseline, costs, factor, value):
    parameter = {"driver_wages": "driver_hourly_wage_usd", "picker_wages": "picker_hourly_wage_usd", "fuel_prices": "gasoline_usd_per_gallon"}[factor]
    updated = dataclasses.replace(costs, parameters={**costs.parameters, parameter: dataclasses.replace(costs.parameters[parameter], value=value)})
    return [_priced(row, updated, row["household_coverage_share"]) for row in baseline]


def _threshold_rows(baseline, coverage, factor, level, value):
    shares = [_share(coverage, int(item)) for item in factor.levels.values()]
    share = _share(coverage, int(value))
    if max(shares) - min(shares) > 1e-6:
        rows = []
        for source in baseline:
            blank = {key: "" for key in source}
            blank.update({key: source[key] for key in ("replication", "strategy_id", "solver_seconds", "rounds", "rounds_not_optimal", "runtime_seconds")})
            blank["household_coverage_share"] = share
            blank["basis"] = "assignment_would_change"
            rows.append(blank)
        return rows
    copied = []
    for source in baseline:
        row = dict(source)
        row["household_coverage_share"] = share
        row["basis"] = "assignment_unchanged"
        copied.append(row)
    return copied


def _label(rows, factor, level, value):
    labeled = []
    for source in rows:
        row = dict(source)
        row.update(
            {
                "factor": factor.name,
                "level": level,
                "level_value": value,
                "unit": factor.unit,
                "baseline_level": factor.baseline_level,
                "basis": row["basis"] if row.get("basis") in {"assignment_unchanged", "assignment_would_change"} else factor.method,
            }
        )
        labeled.append(row)
    return labeled


def _priced(summary, costs, coverage_share):
    cost = run_cost(summary, costs)
    completed = float(summary["orders_completed"])
    row = dict(summary)
    row.update(
        {
            "total_operating_cost_usd": cost.total,
            "fixed_cost_usd": cost.fixed_total,
            "cost_per_completed_order_usd": "" if completed <= 0 else cost.total / completed,
            "solver_seconds": summary["solver_seconds"],
            "rounds": summary["dispatch_rounds"],
            "rounds_not_optimal": summary["rounds_not_optimal"],
            "household_coverage_share": coverage_share,
            "basis": "simulated",
        }
    )
    return row


def _draw(config, inputs, replication, mean_orders, weights, order_offset, duration_offset):
    demand = config.demand
    scenario = config.experiments.scenario
    frame = generate_orders(
        inputs.households,
        scenario=scenario,
        mean_orders=mean_orders,
        item_mean=demand.scenario_value("item_count", scenario),
        basket_mean=demand.scenario_value("basket_value_usd", scenario),
        basket_cv=demand.orders.basket_cv,
        pick_base_minutes=demand.orders.pick_base_minutes,
        pick_minutes_per_item=demand.orders.pick_minutes_per_item,
        hourly_weights=weights,
        operating_day=demand.orders.operating_day,
        timestamp_basis=demand.orders.timestamp_basis,
        peak_hours=demand.orders.peak_hours,
        priority_peak=demand.orders.priority_peak,
        priority_standard=demand.orders.priority_standard,
        random_seed=config.experiments.random_seed,
        seed_offset=order_offset + replication,
    )
    frame["assigned_store_id"] = frame["household_id"].map(inputs.household_store).fillna("")
    frame["assignment_status"] = np.where(frame["assigned_store_id"] != "", "assigned", "unassigned")
    base = [
        order for order in orders_from_frame(frame, scenario, inputs, config)
        if config.simulation.start_minute - 1e-9 <= order.created < config.simulation.end_minute - 1e-9
    ]
    duration_sim = dataclasses.replace(config.simulation, replication_durations_offset=duration_offset)
    durations, _seed = _durations(config, duration_sim, base, 0, replication)
    return base, durations


def _fleet(config, inputs, kept, driver_count, batch):
    full = set(inputs.store_nodes)
    if set(kept) == full and driver_count == config.operations.driver_count:
        drivers = [dataclasses.replace(driver, max_batch_orders=batch) for driver in inputs.drivers]
        return drivers, inputs.driver_nodes, inputs.home_nodes
    zone_of = {driver.home_id: driver.zone_id for driver in inputs.drivers if driver.strategy_id == "dynamic_repositioning"}
    stores = [{**store, "zone_id": zone_of[store["store_id"]]} for store in inputs.stores if store["store_id"] in kept]
    zones = []
    for zone in inputs.zones.itertuples(index=False):
        sample = next(driver for driver in inputs.drivers if driver.strategy_id == "zone_based" and driver.zone_id == zone.zone_id)
        zones.append(
            {
                "zone_id": zone.zone_id,
                "latitude": float(zone.anchor_latitude),
                "longitude": float(zone.anchor_longitude),
                "anchor_id": zone.anchor_id,
                "eligible_store_ids": tuple(store_id for store_id in sample.eligible_store_ids if store_id in kept),
            }
        )
    drivers = build_roster(
        stores,
        zones,
        driver_count=driver_count,
        shift_start_hour=config.operations.shift_start_hour,
        shift_end_hour=config.operations.shift_end_hour,
        max_batch_orders=batch,
    )
    nodes, homes = _driver_nodes(drivers, {key: value for key, value in inputs.store_nodes.items() if key in kept}, inputs.graph, config)
    return drivers, nodes, homes


def _engine(config, inputs, scenario, kept, batch, reposition_minutes):
    engine = engine_settings_from(config, inputs, scenario)
    every = max(1, int(round(float(reposition_minutes) / engine.epoch_minutes)))
    return dataclasses.replace(
        engine,
        round_settings=dataclasses.replace(engine.round_settings, max_batch_orders=batch),
        reposition_every_rounds=every,
        store_nodes={key: value for key, value in engine.store_nodes.items() if key in kept},
        households_by_store={key: value for key, value in engine.households_by_store.items() if key in kept},
        location_nodes={key: value for key, value in engine.location_nodes.items() if key in kept or key not in inputs.store_nodes},
    )


def _settings(config, engine, ops):
    from simulation.fulfillment import SimSettings

    return SimSettings(
        engine=engine,
        store_operations=ops,
        start_minute=config.simulation.start_minute,
        end_minute=config.simulation.end_minute,
        sla_minutes=config.dispatch.delivery_target_minutes,
    )


def _spec(scenario, strategy, replication, pick_scale, traffic, batch):
    from simulation.fulfillment import SimSpec

    return SimSpec(
        run_id=f"exp-{scenario}-{strategy}-r{replication:02d}-p{pick_scale}-t{traffic}-b{batch}",
        scenario=scenario,
        strategy_id=strategy,
        replication=replication,
        method="milp_batch",
        order_source="phase10_generator",
        order_seed=str(replication),
        duration_seed=str(replication),
    )


def _stores(inputs, count: int) -> set:
    ranked = sorted(inputs.store_nodes, key=lambda store_id: (inputs.households_by_store.get(store_id, 0), store_id))
    if not 1 <= count <= len(ranked):
        raise ProjectError(f"number_of_stores {count} is outside 1 through {len(ranked)}; no store was invented")
    return set(ranked[len(ranked) - count :])


def _limit_stores(orders, kept):
    for order in orders:
        if order.state.store_id and order.state.store_id not in kept and not order.state.unserved_reason:
            order.state.status = "unserved"
            order.state.unserved_reason = "no_store_assignment"
    return orders


def _weights(config, name: str):
    baseline = tuple(config.demand.hourly_arrival_weights)
    if name == "baseline":
        return baseline
    if name == "flat":
        return tuple([1.0] * 24)
    if name == "evening_peak":
        scaled = [float(weight) for weight in baseline]
        for hour in range(16, 21):
            scaled[hour] *= 2.0
        return tuple(scaled)
    raise ProjectError(f"unknown hourly profile {name}")


def _mean_orders(config) -> float:
    return config.demand.scenario_value("mean_orders_per_scenario", config.experiments.scenario)


def _share(frame, minutes: int) -> float:
    rows = frame[(frame["record_type"] == "threshold_coverage") & (frame["store_id"] == "any_store") & (frame["threshold_minutes"] == minutes)]
    if len(rows) != 1:
        raise ProjectError(f"coverage_summary has no any-store row for {minutes} minutes")
    return float(rows.iloc[0]["household_share"])


def _read_coverage(config) -> pd.DataFrame:
    path = config.service.resolved_outputs(config.project_root)["coverage_summary"]
    if not path.is_file():
        raise ProjectError(f"Phase 10 requires {path}. Run Phase 4 first.")
    return pd.read_csv(path)


def _same(value, baseline) -> bool:
    if isinstance(value, str) or isinstance(baseline, str):
        return value == baseline
    return abs(float(value) - float(baseline)) <= 1e-9


def _ci(values: pd.Series):
    from simulation.phase7 import _interval

    return _interval(values.to_numpy(dtype=float))


def _break_even_value(group, costs):
    from evaluation.sensitivity import _break_even

    estimate = _break_even(group, costs)
    return "" if estimate is None else round(estimate, 1)


def _charts(impacts, search, experiments):
    sla = impacts[impacts["metric"] == "sla_share_of_received"]
    cost = impacts[impacts["metric"] == "cost_per_completed_order_usd"]
    short = {
        "daily_order_volume": "order volume",
        "hourly_demand_distribution": "hourly profile",
        "number_of_stores": "stores",
        "number_of_drivers": "drivers",
        "driver_wages": "driver wage",
        "picker_wages": "picker wage",
        "fuel_prices": "fuel price",
        "picking_capacity": "pickers",
        "picking_time": "pick time",
        "travel_time_thresholds": "travel threshold",
        "traffic_multiplier": "traffic",
        "batch_size": "batch size",
        "driver_repositioning_frequency": "repositioning",
        "store_capacity": "staging slots",
    }
    factors = list(sla.groupby("factor")["absolute_difference"].max().sort_values(ascending=False).index)
    labels = [short.get(factor, factor) for factor in factors]
    note = "Absolute change from the baseline replication mean. Intervals are not adjusted for the number of factors. " + " ".join(experiments.note.split())

    def series(frame):
        built = []
        for strategy in STRATEGY_IDS:
            subset = frame[frame["strategy_id"] == strategy].set_index("factor")
            built.append((LABELS[strategy], [float(subset.loc[factor, "absolute_difference"]) for factor in factors], COLORS[strategy]))
        return built

    grid = search[search["strategy_id"] == "store_anchored"].sort_values(["pickers_per_store", "driver_count"])
    categories = [f"{int(row.pickers_per_store)} pickers, {int(row.driver_count)} drivers" for row in grid.itertuples()]
    return [
        ("Largest SLA change from baseline", labels, series(sla), "Absolute change in share", note),
        ("Largest cost change from baseline", labels, series(cost), "Absolute change in USD per completed order", note),
        (
            "Staffing search, store-anchored SLA",
            categories,
            [("Store-anchored", [float(row.sla_share_of_received) for row in grid.itertuples()], COLORS["store_anchored"])],
            "Share of received orders inside the target",
            experiments.optimization.note.strip(),
        ),
    ]


def _write_summary(path, config, results, impacts, search, observed, runtime) -> None:
    from evaluation.experiment_report import render_summary

    path.write_text(render_summary(config, results, impacts, search, observed, runtime), encoding="utf-8")


def main(argv: list[str] | None = None) -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Phase 10 sensitivity and optimization experiments")
    parser.parse_args(argv)
    result = run_phase10()
    print(f"Phase 10 observations: {result['observations']}. Replications: {result['replications']}.")
    print(f"Dispatch rounds that were not optimal: {result['rounds_not_optimal']}.")
    for key, output in result["outputs"].items():
        print(f"{key}: {output}")
    print(f"Runtime seconds: {result['runtime_seconds']}.")


if __name__ == "__main__":
    main()
