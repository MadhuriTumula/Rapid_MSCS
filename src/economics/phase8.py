"""Run Phase 8: operating cost and financial model.

Execute from the repository root after Phase 7:

    .venv/bin/python -m economics.phase8

Costs are priced from the Phase 7 simulation summary and ``config/costs.yaml``.
Change a value in that file and run again to recalculate every output.
"""

import argparse
import math
import time
from pathlib import Path

import numpy as np
import pandas as pd

from economics.cost_model import (
    DRIVER_LABOR,
    FORMULAS,
    PICKER_LABOR,
    SIMULATION_COLUMNS,
    VEHICLE_COSTS,
    break_even_orders,
    revenue_per_completed_order,
    run_cost,
)
from economics.financial_report import write_financial_summary
from simulation.phase7 import _interval
from utils.config import SCENARIO_NAMES, STRATEGY_IDS, load_project
from utils.cost_config import CATEGORIES
from utils.exceptions import ProjectError
from utils.logging import configure_logging

DATA_CLASS = "estimated_value"
INPUT_NOTE = "Estimated from simulated Phase 7 activity priced with sourced and assumed parameters in costs.yaml."
COMPARISON_METRICS = (
    ("total_operating_cost_usd", "USD per day"),
    ("monthly_operating_cost_usd", "USD per month"),
    ("cost_per_received_order_usd", "USD per order"),
    ("cost_per_completed_order_usd", "USD per order"),
    ("driver_labor_cost_usd", "USD per day"),
    ("picker_labor_cost_usd", "USD per day"),
    ("fuel_cost_usd", "USD per day"),
    ("vehicle_cost_usd", "USD per day"),
    ("store_fulfillment_cost_usd", "USD per day"),
    ("last_mile_delivery_cost_usd", "USD per day"),
    ("other_operating_cost_usd", "USD per day"),
    ("driver_miles", "miles per day"),
    ("operating_cost_per_mile_usd", "USD per mile"),
    ("vehicle_and_fuel_cost_per_mile_usd", "USD per mile"),
    ("fixed_cost_usd", "USD per day"),
    ("variable_cost_per_completed_order_usd", "USD per order"),
    ("assumed_revenue_usd", "USD per day"),
    ("assumed_revenue_per_completed_order_usd", "USD per order"),
    ("contribution_per_completed_order_usd", "USD per order"),
    ("daily_result_after_estimated_costs_usd", "USD per day"),
    ("orders_received", "orders per day"),
    ("orders_completed", "orders per day"),
)


def run_phase8(project_root: Path | None = None) -> dict[str, object]:
    """Price every simulated run, aggregate by scenario and strategy, and write outputs."""
    started = time.perf_counter()
    config = load_project(project_root)
    logger = configure_logging(config.project_root)
    costs = config.costs
    root = config.project_root
    outputs = costs.resolved_outputs(root)
    summary = read_simulation_summary(costs.resolved_summary(root))
    runs = price_runs(summary, costs)
    breakdown = cost_breakdown(summary, costs)
    comparison = strategy_cost_comparison(runs)
    break_even = break_even_analysis(summary, costs)
    for key, frame in (("cost_breakdown", breakdown), ("strategy_cost_comparison", comparison), ("break_even_analysis", break_even)):
        outputs[key].parent.mkdir(parents=True, exist_ok=True)
        frame.to_csv(outputs[key], index=False)
    write_financial_summary(outputs["financial_summary"], config, runs, breakdown, break_even)
    runtime = time.perf_counter() - started
    logger.info("Phase 8 runs priced=%s runtime=%.2fs", len(runs), runtime)
    base = break_even[break_even["base_case"]]
    return {
        "runs_priced": len(runs),
        "scenarios": tuple(runs["scenario"].unique()),
        "replications": int(runs["replication"].nunique()),
        "not_estimated": [item.name for item in costs.components if item.method == "not_estimated"],
        "base_break_even": base[["scenario", "strategy_id", "break_even_completed_orders_per_day", "simulated_completed_orders_per_day"]],
        "outputs": {key: str(path) for key, path in outputs.items()},
        "runtime_seconds": round(runtime, 2),
    }


def read_simulation_summary(path: Path) -> pd.DataFrame:
    if not path.is_file():
        raise ProjectError(f"Phase 8 requires {path}. Run Phase 7 first.")
    frame = pd.read_csv(path)
    missing = [name for name in SIMULATION_COLUMNS if name not in frame.columns]
    if missing:
        raise ProjectError(f"{path} lacks {missing}. Re-run Phase 7 to record miles, packing minutes, and baskets.")
    if not frame["data_class"].eq("simulated_result").all():
        raise ProjectError("Phase 8 prices only rows labeled simulated_result")
    if frame.duplicated(["scenario", "strategy_id", "replication"]).any():
        raise ProjectError("simulation_summary has duplicate scenario, strategy, and replication rows")
    counts = frame.groupby(["scenario", "strategy_id"]).size()
    if counts.nunique() != 1 or set(frame["strategy_id"]) != set(STRATEGY_IDS):
        raise ProjectError("every scenario needs all three strategies with the same replications")
    return frame


def price_runs(summary: pd.DataFrame, costs) -> pd.DataFrame:
    """One row per simulated run with every comparison metric."""
    p = {name: parameter.value for name, parameter in costs.parameters.items()}
    days = p["operating_days_per_month"]
    rows = []
    for row in summary.to_dict("records"):
        cost = run_cost(row, costs)
        total = cost.total
        received = float(row["orders_received"])
        completed = float(row["orders_completed"])
        miles = float(row["driver_miles"])
        revenue_each = revenue_per_completed_order(row, p["delivery_fee_usd_per_order"], p["basket_margin_share"])
        variable_each = _divide(cost.variable_total, completed)
        by_category = {
            category: sum(cost.amounts[item.name] or 0.0 for item in costs.components if item.category == category)
            for category in CATEGORIES
        }
        rows.append(
            {
                "run_id": row["run_id"],
                "scenario": row["scenario"],
                "strategy_id": row["strategy_id"],
                "replication": int(row["replication"]),
                **{f"component_{name}": amount for name, amount in cost.amounts.items()},
                "total_operating_cost_usd": total,
                "monthly_operating_cost_usd": total * days,
                "cost_per_received_order_usd": _divide(total, received),
                "cost_per_completed_order_usd": _divide(total, completed),
                "driver_labor_cost_usd": cost.subtotal(DRIVER_LABOR),
                "picker_labor_cost_usd": cost.subtotal(PICKER_LABOR),
                "fuel_cost_usd": cost.subtotal(("fuel",)),
                "vehicle_cost_usd": cost.subtotal(VEHICLE_COSTS),
                "store_fulfillment_cost_usd": by_category["store_fulfillment"],
                "last_mile_delivery_cost_usd": by_category["last_mile_delivery"],
                "other_operating_cost_usd": by_category["other_operating"],
                "driver_miles": miles,
                "operating_cost_per_mile_usd": _divide(total, miles),
                "vehicle_and_fuel_cost_per_mile_usd": _divide(cost.subtotal(VEHICLE_COSTS + ("fuel",)), miles),
                "fixed_cost_usd": cost.fixed_total,
                "variable_cost_per_completed_order_usd": variable_each,
                "assumed_revenue_usd": revenue_each * completed,
                "assumed_revenue_per_completed_order_usd": revenue_each,
                "contribution_per_completed_order_usd": None if variable_each is None else revenue_each - variable_each,
                "daily_result_after_estimated_costs_usd": revenue_each * completed - total,
                "orders_received": received,
                "orders_completed": completed,
            }
        )
    return pd.DataFrame(rows)


def cost_breakdown(summary: pd.DataFrame, costs) -> pd.DataFrame:
    """Mean daily cost by component, with the formula, parameters, and sources behind it."""
    runs = price_runs(summary, costs)
    days = costs.value("operating_days_per_month")
    rows = []
    for (scenario, strategy), group in _groups(runs):
        total = group["total_operating_cost_usd"].mean()
        completed = group["orders_completed"].mean()
        miles = group["driver_miles"].mean()
        for component in costs.components:
            values = group[f"component_{component.name}"]
            estimated = component.method != "not_estimated"
            mean = float(values.mean()) if estimated else None
            low, high = _interval(values.to_numpy(dtype=float)) if estimated else ("", "")
            formula = FORMULAS.get(component.name)
            names = formula.parameters if component.method == "formula" else ()
            parameters = [costs.parameters[name] for name in names]
            rows.append(
                {
                    "scenario": scenario,
                    "strategy_id": strategy,
                    "category": component.category,
                    "component": component.name,
                    "method": component.method,
                    "included_in_total": estimated,
                    "cost_behavior": formula.behavior if component.method == "formula" else ("fixed" if estimated else ""),
                    "replications": len(group),
                    "daily_cost_mean_usd": _round(mean),
                    "daily_cost_ci95_low_usd": low,
                    "daily_cost_ci95_high_usd": high,
                    "monthly_cost_mean_usd": _round(None if mean is None else mean * days),
                    "share_of_estimated_total": _round(None if mean is None else _divide(mean, total)),
                    "cost_per_completed_order_usd": _round(None if mean is None else _divide(mean, completed)),
                    "cost_per_mile_usd": _round(None if mean is None else _divide(mean, miles)),
                    "formula": _formula_text(component, formula),
                    "simulation_inputs": ";".join(formula.inputs) if component.method == "formula" else "",
                    "parameter_values": ";".join(f"{item.name}={item.value:g}" for item in parameters),
                    "parameter_bases": ";".join(f"{item.name}={item.basis}" for item in parameters),
                    "source_ids": ";".join(sorted({item.source_id for item in parameters if item.source_id})),
                    "note": component.note,
                    "data_class": DATA_CLASS if estimated else "not_estimated",
                }
            )
        excluded = ";".join(item.name for item in costs.components if item.method == "not_estimated")
        rows.append(
            {
                "scenario": scenario,
                "strategy_id": strategy,
                "category": "all",
                "component": "total_estimated_operating_cost",
                "method": "sum",
                "included_in_total": True,
                "cost_behavior": "",
                "replications": len(group),
                "daily_cost_mean_usd": _round(total),
                "daily_cost_ci95_low_usd": _interval(group["total_operating_cost_usd"].to_numpy(dtype=float))[0],
                "daily_cost_ci95_high_usd": _interval(group["total_operating_cost_usd"].to_numpy(dtype=float))[1],
                "monthly_cost_mean_usd": _round(total * days),
                "share_of_estimated_total": 1.0,
                "cost_per_completed_order_usd": _round(_divide(total, completed)),
                "cost_per_mile_usd": _round(_divide(total, miles)),
                "formula": "sum of components with method formula or daily_amount",
                "simulation_inputs": "",
                "parameter_values": f"operating_days_per_month={days:g}",
                "parameter_bases": f"operating_days_per_month={costs.parameters['operating_days_per_month'].basis}",
                "source_ids": "",
                "note": f"Excludes not-estimated components: {excluded or 'none'}.",
                "data_class": DATA_CLASS,
            }
        )
    return pd.DataFrame(rows)


def strategy_cost_comparison(runs: pd.DataFrame) -> pd.DataFrame:
    """Mean, 95 percent t interval, and paired difference from store-anchored for each metric."""
    rows = []
    for scenario in [name for name in SCENARIO_NAMES if name in set(runs["scenario"])]:
        group = runs[runs["scenario"] == scenario]
        baseline = group[group["strategy_id"] == "store_anchored"].set_index("replication")
        for strategy in STRATEGY_IDS:
            subset = group[group["strategy_id"] == strategy].set_index("replication")
            for metric, unit in COMPARISON_METRICS:
                values = pd.to_numeric(subset[metric], errors="coerce").dropna()
                low, high = _interval(values.to_numpy(dtype=float))
                row = {
                    "scenario": scenario,
                    "strategy_id": strategy,
                    "metric": metric,
                    "unit": unit,
                    "replications": int(values.size),
                    "mean": _round(float(values.mean()) if values.size else None),
                    "std": _round(float(values.std(ddof=1)) if values.size > 1 else None),
                    "ci95_low": low,
                    "ci95_high": high,
                    "paired_diff_vs_store_anchored_mean": "",
                    "paired_diff_ci95_low": "",
                    "paired_diff_ci95_high": "",
                }
                if strategy != "store_anchored":
                    other = pd.to_numeric(baseline[metric], errors="coerce")
                    paired = (values - other.reindex(values.index)).dropna()
                    diff_low, diff_high = _interval(paired.to_numpy(dtype=float))
                    row["paired_diff_vs_store_anchored_mean"] = _round(float(paired.mean()) if paired.size else None)
                    row["paired_diff_ci95_low"] = diff_low
                    row["paired_diff_ci95_high"] = diff_high
                row["revenue_basis"] = "assumed" if "revenue" in metric or "contribution" in metric or "result" in metric else ""
                row["data_class"] = DATA_CLASS
                rows.append(row)
    return pd.DataFrame(rows)


def break_even_analysis(summary: pd.DataFrame, costs) -> pd.DataFrame:
    """Break-even completed orders per day across the revenue assumption grid.

    Fixed cost, variable cost per completed order, and the mean delivered
    basket come from the replication means of each scenario and strategy.
    """
    runs = price_runs(summary, costs)
    base_fee = costs.value("delivery_fee_usd_per_order")
    base_share = costs.value("basket_margin_share")
    capacity = runs.groupby(["strategy_id", "scenario"])["orders_completed"].mean().groupby(level=0).max()
    rows = []
    for (scenario, strategy), group in _groups(runs):
        source = summary[(summary["scenario"] == scenario) & (summary["strategy_id"] == strategy)]
        completed = float(group["orders_completed"].mean())
        received = float(group["orders_received"].mean())
        fixed = float(group["fixed_cost_usd"].mean())
        variable_each = _divide(float((group["total_operating_cost_usd"] - group["fixed_cost_usd"]).mean()), completed)
        basket = _divide(float(source["basket_value_delivered_usd"].mean()), completed)
        for fee in costs.sensitivity["delivery_fee_usd_per_order"]:
            for share in costs.sensitivity["basket_margin_share"]:
                revenue = fee + share * (basket or 0.0)
                orders = None if variable_each is None else break_even_orders(fixed, revenue, variable_each)
                if orders is None:
                    status = "no_positive_contribution"
                elif orders <= completed:
                    status = "covered_at_simulated_volume"
                elif orders <= capacity[strategy]:
                    status = "above_this_scenario_within_simulated_capacity"
                else:
                    status = "above_simulated_capacity"
                rows.append(
                    {
                        "scenario": scenario,
                        "strategy_id": strategy,
                        "delivery_fee_usd_per_order": fee,
                        "basket_margin_share": share,
                        "base_case": math.isclose(fee, base_fee) and math.isclose(share, base_share),
                        "fixed_daily_cost_usd": _round(fixed),
                        "variable_cost_per_completed_order_usd": _round(variable_each),
                        "mean_delivered_basket_usd": _round(basket),
                        "assumed_revenue_per_completed_order_usd": _round(revenue),
                        "contribution_per_completed_order_usd": _round(None if variable_each is None else revenue - variable_each),
                        "break_even_completed_orders_per_day": _round(orders, 1),
                        "simulated_completed_orders_per_day": _round(completed, 1),
                        "simulated_received_orders_per_day": _round(received, 1),
                        "max_simulated_completed_orders_per_day": _round(float(capacity[strategy]), 1),
                        "break_even_status": status,
                        "revenue_basis": "assumed",
                        "data_class": DATA_CLASS,
                    }
                )
    return pd.DataFrame(rows)


def _groups(runs: pd.DataFrame):
    for scenario in [name for name in SCENARIO_NAMES if name in set(runs["scenario"])]:
        for strategy in STRATEGY_IDS:
            group = runs[(runs["scenario"] == scenario) & (runs["strategy_id"] == strategy)]
            if not group.empty:
                yield (scenario, strategy), group


def _formula_text(component, formula) -> str:
    if component.method == "formula":
        return formula.text
    if component.method == "daily_amount":
        return f"assumed daily amount {component.daily_amount_usd:g} USD"
    return "not estimated"


def _divide(numerator: float, denominator: float) -> float | None:
    return None if not denominator else float(numerator) / float(denominator)


def _round(value, digits: int = 4):
    if value is None or (isinstance(value, float) and not np.isfinite(value)):
        return ""
    return round(float(value), digits)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Phase 8 operating cost and financial model")
    parser.parse_args(argv)
    result = run_phase8()
    print(f"Phase 8 priced {result['runs_priced']} simulated runs ({', '.join(result['scenarios'])}; {result['replications']} replications).")
    print(f"Not estimated and excluded from totals: {', '.join(result['not_estimated']) or 'none'}.")
    print("Base-case break-even, completed orders per day (assumed revenue):")
    print(result["base_break_even"].to_string(index=False))
    for key, path in result["outputs"].items():
        print(f"{key}: {path}")
    print(f"Runtime seconds: {result['runtime_seconds']}.")


if __name__ == "__main__":
    main()
