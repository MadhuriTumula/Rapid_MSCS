"""Build the Phase 9 comparison from the Phase 4, 7, and 8 outputs.

The three simulated strategies must share orders within each replication.
Their service and cost figures are the published Phase 7 and Phase 8 means.
The retailer-operated row reuses one strategy's service results and reprices
labor. The third-party row leaves unmeasured service metrics empty and prices
a labeled counterfactual. Neither reference is a company's result.
"""

import dataclasses

import pandas as pd

from economics.cost_model import PICKER_LABOR, break_even_orders, run_cost
from economics.phase8 import break_even_analysis, price_runs
from simulation.phase7 import _interval
from utils.config import SCENARIO_NAMES, STRATEGY_IDS
from utils.exceptions import ProjectError

DELIVERY_TIME_DEFINITION = "minutes from order arrival to drop-off"
SERVICE_METRICS = {
    "orders_received": "orders_received",
    "completed_orders": "orders_completed",
    "unserved_orders": "orders_unserved",
    "average_delivery_time_minutes": "mean_fulfillment_minutes",
    "delivery_time_p90_minutes": "p90_fulfillment_minutes",
    "driving_leg_minutes": "mean_delivery_minutes",
    "sla_attainment": "sla_share_of_received",
    "driver_utilization": "driver_utilization_share",
    "orders_per_driver_hour": "orders_per_driver_hour",
    "picker_utilization": "picker_utilization_share",
    "mean_order_wait_minutes": "mean_order_wait_minutes",
}
UNAVAILABLE_SERVICE = (
    "completed_orders",
    "unserved_orders",
    "average_delivery_time_minutes",
    "delivery_time_p90_minutes",
    "driving_leg_minutes",
    "sla_attainment",
    "driver_utilization",
    "orders_per_driver_hour",
    "picker_utilization",
    "mean_order_wait_minutes",
)
CI_METRICS = ("average_delivery_time_minutes", "sla_attainment")
REFERENCE_ORDER = ("retailer_operated", "third_party_delivery")


def build_comparison(
    summary, performance, costs_table, break_even, coverage, costs, comparison, sla_minutes, strategy_notes
) -> pd.DataFrame:
    """One row per scenario and strategy, including the two labeled references."""
    _require_identical_demand(summary, sla_minutes)
    _require_published_costs(summary, costs_table, break_even, costs)
    household_share, population_share, assigned, total = _coverage(coverage)
    coverage_percentage = round(household_share * 100.0, 4)
    rows = []
    simulated = {}
    for scenario in _scenarios(summary):
        for strategy in STRATEGY_IDS:
            row = _simulated_row(
                scenario, strategy, performance, costs_table, break_even, coverage_percentage, population_share, strategy_notes
            )
            simulated[(scenario, strategy)] = row
            rows.append(row)
        rows.append(_retailer_row(scenario, simulated, summary, costs, comparison, coverage_percentage))
        rows.append(_third_party_row(scenario, simulated, summary, costs, comparison, coverage_percentage, population_share))
    frame = pd.DataFrame(rows)
    frame.attrs["assigned_households"] = assigned
    frame.attrs["households"] = total
    return frame


def _require_identical_demand(summary: pd.DataFrame, sla_minutes: float) -> None:
    needed = {"scenario", "strategy_id", "replication", "orders_received", "sla_target_minutes", "data_class"}
    missing = needed - set(summary.columns)
    if missing:
        raise ProjectError(f"simulation_summary lacks {sorted(missing)}. Re-run Phase 7.")
    if not summary["data_class"].eq("simulated_result").all():
        raise ProjectError("Phase 9 reads only simulated_result rows")
    counts = summary.groupby(["scenario", "replication"])["strategy_id"].nunique()
    if counts.empty or (counts != len(STRATEGY_IDS)).any():
        raise ProjectError("every replication must contain all three simulated strategies")
    for column in ("orders_received", "order_seed"):
        if column not in summary.columns:
            continue
        spread = summary.groupby(["scenario", "replication"])[column].nunique(dropna=False)
        if (spread != 1).any():
            raise ProjectError(f"strategies do not share {column}; Phase 9 refuses mixed demand")
    targets = summary["sla_target_minutes"].dropna().unique()
    if len(targets) != 1 or abs(float(targets[0]) - sla_minutes) > 1e-6:
        raise ProjectError("the simulation SLA does not match the configured delivery target")


def _require_published_costs(summary, costs_table, break_even, costs) -> None:
    """The comparison repeats the Phase 8 tables. A mismatch means those tables are stale."""
    priced = price_runs(summary, costs)
    recomputed = break_even_analysis(summary, costs)
    for scenario in _scenarios(summary):
        for strategy in STRATEGY_IDS:
            fresh = priced[(priced["scenario"] == scenario) & (priced["strategy_id"] == strategy)]
            published = _cost_row(costs_table, scenario, strategy, "cost_per_completed_order_usd")
            got = round(float(fresh["cost_per_completed_order_usd"].mean()), 4)
            if abs(got - float(published["mean"])) > 5e-4:
                raise ProjectError(
                    f"Phase 8 cost for {scenario}/{strategy} does not match the simulation. Re-run Phase 8."
                )
            base = _break_even_row(break_even, scenario, strategy)
            again = recomputed[
                (recomputed["scenario"] == scenario)
                & (recomputed["strategy_id"] == strategy)
                & recomputed["base_case"].map(_is_true)
            ]
            if len(again) != 1:
                raise ProjectError(f"could not recompute break-even for {scenario}/{strategy}")
            if abs(float(again.iloc[0]["break_even_completed_orders_per_day"]) - float(base["break_even_completed_orders_per_day"])) > 0.05:
                raise ProjectError(f"Phase 8 break-even for {scenario}/{strategy} does not match. Re-run Phase 8.")


def _simulated_row(scenario, strategy, performance, costs_table, break_even, coverage_percentage, population_share, strategy_notes) -> dict:
    row = _blank(scenario, strategy, "simulated_strategy")
    row["service_availability"] = "simulated"
    row["cost_availability"] = "phase8_estimate"
    row["coverage_availability"] = "study_area_assignment"
    row["break_even_availability"] = "phase8_base_case"
    row["service_data_class"] = "simulated_result"
    row["cost_data_class"] = "estimated_value"
    row["coverage_data_class"] = "derived"
    for column, metric in SERVICE_METRICS.items():
        published = _performance_row(performance, scenario, strategy, metric)
        row[column] = _num(published["mean"])
        if column in CI_METRICS:
            row[f"{column}_ci95_low"] = _num(published["ci95_low"])
            row[f"{column}_ci95_high"] = _num(published["ci95_high"])
        if column == "sla_attainment":
            row["sla_paired_diff_vs_store_anchored"] = _num(published["paired_diff_vs_store_anchored_mean"])
    cost = _cost_row(costs_table, scenario, strategy, "cost_per_completed_order_usd")
    row["cost_per_completed_order_usd"] = _num(cost["mean"])
    row["cost_per_completed_order_ci95_low"] = _num(cost["ci95_low"])
    row["cost_per_completed_order_ci95_high"] = _num(cost["ci95_high"])
    row["cost_paired_diff_vs_store_anchored_usd"] = _num(cost["paired_diff_vs_store_anchored_mean"])
    row["total_operating_cost_usd"] = _num(_cost_row(costs_table, scenario, strategy, "total_operating_cost_usd")["mean"])
    point = _break_even_row(break_even, scenario, strategy)
    row["break_even_completed_orders_per_day"] = _num(point["break_even_completed_orders_per_day"], 1)
    row["simulated_completed_orders_per_day"] = _num(point["simulated_completed_orders_per_day"], 1)
    row["coverage_percentage"] = coverage_percentage
    row["population_coverage_percentage"] = "" if population_share is None else round(population_share * 100.0, 4)
    row["delivery_time_definition"] = DELIVERY_TIME_DEFINITION
    row["operating_assumption"] = " ".join(strategy_notes[strategy].split())
    row["unavailable_metrics"] = ""
    return row


def _retailer_row(scenario, simulated, summary, costs, comparison, coverage_percentage) -> dict:
    reference = comparison.retailer_operated
    source = dict(simulated[(scenario, reference.reuse_strategy_id)])
    row = _blank(scenario, reference.strategy_id, "external_reference")
    for column in SERVICE_METRICS:
        row[column] = source[column]
    for column in ("average_delivery_time_minutes_ci95_low", "average_delivery_time_minutes_ci95_high", "sla_attainment_ci95_low", "sla_attainment_ci95_high"):
        row[column] = source[column]
    row["sla_paired_diff_vs_store_anchored"] = 0.0 if reference.reuse_strategy_id == "store_anchored" else ""
    row["service_availability"] = f"estimated_from_{reference.reuse_strategy_id}_simulation"
    row["service_data_class"] = "estimated_value"
    row["coverage_percentage"] = coverage_percentage
    row["population_coverage_percentage"] = source["population_coverage_percentage"]
    row["coverage_availability"] = "study_area_assignment"
    row["coverage_data_class"] = "derived"
    row["delivery_time_definition"] = DELIVERY_TIME_DEFINITION
    burdened = _with_burden(costs, reference.labor_burden_multiplier)
    subset = summary[(summary["scenario"] == scenario) & (summary["strategy_id"] == reference.reuse_strategy_id)].copy()
    subset["strategy_id"] = reference.strategy_id
    priced = price_runs(subset, burdened)
    orders, completed = _break_even_from_activity(priced, subset, burdened)
    _fill_cost(row, priced, "estimated_employee_burden")
    row["break_even_completed_orders_per_day"] = "" if orders is None else round(orders, 1)
    row["simulated_completed_orders_per_day"] = round(completed, 1)
    row["break_even_availability"] = "estimated_employee_burden"
    anchored = priced_anchor_cost(summary, costs, scenario, reference.reuse_strategy_id)
    row["cost_paired_diff_vs_store_anchored_usd"] = _paired_cost_diff(priced, anchored)
    row["operating_assumption"] = " ".join(reference.note.split())
    row["unavailable_metrics"] = ""
    return row


def _third_party_row(scenario, simulated, summary, costs, comparison, coverage_percentage, population_share) -> dict:
    reference = comparison.third_party_delivery
    row = _blank(scenario, reference.strategy_id, "external_reference")
    for column in UNAVAILABLE_SERVICE:
        row[column] = ""
    row["orders_received"] = simulated[(scenario, reference.volume_strategy_id)]["orders_received"]
    row["service_availability"] = "unavailable"
    row["service_data_class"] = "unavailable"
    row["delivery_time_definition"] = ""
    row["coverage_percentage"] = coverage_percentage
    row["population_coverage_percentage"] = "" if population_share is None else round(population_share * 100.0, 4)
    row["coverage_availability"] = "assumed_same_study_area"
    row["coverage_data_class"] = "assumed_input"
    runs = _partner_runs(summary, costs, scenario, reference.volume_strategy_id)
    _fill_cost(row, runs, "counterfactual_partner_payment")
    completed = float(runs["orders_completed"].mean())
    fixed = float(runs["fixed_cost_usd"].mean())
    variable_each = float((runs["total_operating_cost_usd"] - runs["fixed_cost_usd"]).mean()) / completed
    basket_each = float(runs["basket_value_delivered_usd"].mean()) / completed
    fee = costs.value("delivery_fee_usd_per_order")
    # The fee is inside variable cost and is paid to the partner, so retained revenue is the basket margin.
    store_variable = variable_each - fee
    orders = break_even_orders(fixed, costs.value("basket_margin_share") * basket_each, store_variable)
    row["break_even_completed_orders_per_day"] = "" if orders is None else round(orders, 1)
    row["simulated_completed_orders_per_day"] = ""
    row["counterfactual_completed_orders"] = round(completed, 4)
    row["break_even_availability"] = "counterfactual_partner_payment"
    row["partner_payment_usd_per_completed_order"] = fee
    anchored = priced_anchor_cost(summary, costs, scenario, "store_anchored")
    row["cost_paired_diff_vs_store_anchored_usd"] = _paired_cost_diff(runs, anchored)
    row["operating_assumption"] = " ".join(reference.note.split())
    row["unavailable_metrics"] = ";".join(UNAVAILABLE_SERVICE)
    return row


def _partner_runs(summary, costs, scenario, volume_strategy) -> pd.DataFrame:
    """Store labor plus the assumed fee paid to a partner, on one strategy's completed orders."""
    fee = costs.value("delivery_fee_usd_per_order")
    subset = summary[(summary["scenario"] == scenario) & (summary["strategy_id"] == volume_strategy)]
    rows = []
    for record in subset.to_dict("records"):
        base = run_cost(record, costs)
        store_cost = base.subtotal(name for name in PICKER_LABOR if base.amounts[name] is not None)
        store_variable = sum(base.variable[name] for name in PICKER_LABOR if name in base.variable)
        for component in costs.components:
            if component.category != "store_fulfillment" or component.name in PICKER_LABOR:
                continue
            amount = base.amounts[component.name]
            if amount is None:
                continue
            store_cost += amount
            store_variable += base.variable[component.name]
        completed = float(record["orders_completed"])
        payment = fee * completed
        total = store_cost + payment
        rows.append(
            {
                "replication": int(record["replication"]),
                "orders_completed": completed,
                "basket_value_delivered_usd": float(record["basket_value_delivered_usd"]),
                "total_operating_cost_usd": total,
                "fixed_cost_usd": total - (store_variable + payment),
                "cost_per_completed_order_usd": total / completed if completed else None,
            }
        )
    return pd.DataFrame(rows)


def priced_anchor_cost(summary, costs, scenario, strategy) -> pd.DataFrame:
    subset = summary[(summary["scenario"] == scenario) & (summary["strategy_id"] == strategy)]
    return price_runs(subset, costs)


def _fill_cost(row, priced, availability) -> None:
    values = priced["cost_per_completed_order_usd"].to_numpy(dtype=float)
    low, high = _interval(values)
    row["cost_per_completed_order_usd"] = round(float(values.mean()), 4)
    row["cost_per_completed_order_ci95_low"] = low
    row["cost_per_completed_order_ci95_high"] = high
    row["total_operating_cost_usd"] = round(float(priced["total_operating_cost_usd"].mean()), 4)
    row["cost_availability"] = availability
    row["cost_data_class"] = "estimated_value"


def _paired_cost_diff(priced, anchored) -> float:
    left = priced.set_index("replication")["cost_per_completed_order_usd"]
    right = anchored.set_index("replication")["cost_per_completed_order_usd"]
    return round(float((left - right.reindex(left.index)).mean()), 4)


def _break_even_from_activity(priced, activity, costs):
    """Same break-even as Phase 8: fixed mean divided by contribution at the mean basket."""
    completed = float(priced["orders_completed"].mean())
    if completed <= 0:
        return None, completed
    fixed = float(priced["fixed_cost_usd"].mean())
    variable_each = float((priced["total_operating_cost_usd"] - priced["fixed_cost_usd"]).mean()) / completed
    basket_each = float(activity["basket_value_delivered_usd"].mean()) / completed
    revenue_each = costs.value("delivery_fee_usd_per_order") + costs.value("basket_margin_share") * basket_each
    return break_even_orders(fixed, revenue_each, variable_each), completed


def _with_burden(costs, multiplier):
    parameters = dict(costs.parameters)
    parameters["labor_burden_multiplier"] = dataclasses.replace(parameters["labor_burden_multiplier"], value=multiplier)
    return dataclasses.replace(costs, parameters=parameters)


def _coverage(frame: pd.DataFrame):
    assignment = frame[frame["record_type"] == "assignment"]
    if len(assignment) != 1:
        raise ProjectError("coverage_summary needs exactly one assignment row")
    run = frame[frame["record_type"] == "run"]
    if len(run) != 1:
        raise ProjectError("coverage_summary needs exactly one run row")
    assigned = float(assignment.iloc[0]["households"])
    total = float(run.iloc[0]["households"])
    share = float(assignment.iloc[0]["household_share"])
    if total <= 0 or abs(assigned / total - share) > 1e-3:
        raise ProjectError("coverage household share does not match its counts")
    threshold = assignment.iloc[0]["threshold_minutes"]
    population = frame[
        (frame["record_type"] == "threshold_coverage")
        & (frame["store_id"] == "any_store")
        & (frame["threshold_minutes"] == threshold)
    ]
    population_share = None if population.empty else float(population.iloc[0]["population_share"])
    return share, population_share, int(assigned), int(total)


def _blank(scenario, strategy, role) -> dict:
    return {
        "scenario": scenario,
        "strategy_id": strategy,
        "strategy_role": role,
        "demand_basis": "identical_phase7_scenarios",
        "geography_basis": "phase4_study_network",
        "service_availability": "",
        "cost_availability": "",
        "coverage_availability": "",
        "break_even_availability": "",
        "orders_received": "",
        "completed_orders": "",
        "unserved_orders": "",
        "average_delivery_time_minutes": "",
        "average_delivery_time_minutes_ci95_low": "",
        "average_delivery_time_minutes_ci95_high": "",
        "delivery_time_p90_minutes": "",
        "driving_leg_minutes": "",
        "delivery_time_definition": "",
        "sla_attainment": "",
        "sla_attainment_ci95_low": "",
        "sla_attainment_ci95_high": "",
        "sla_paired_diff_vs_store_anchored": "",
        "driver_utilization": "",
        "orders_per_driver_hour": "",
        "picker_utilization": "",
        "mean_order_wait_minutes": "",
        "cost_per_completed_order_usd": "",
        "cost_per_completed_order_ci95_low": "",
        "cost_per_completed_order_ci95_high": "",
        "cost_paired_diff_vs_store_anchored_usd": "",
        "total_operating_cost_usd": "",
        "coverage_percentage": "",
        "population_coverage_percentage": "",
        "break_even_completed_orders_per_day": "",
        "simulated_completed_orders_per_day": "",
        "counterfactual_completed_orders": "",
        "partner_payment_usd_per_completed_order": "",
        "operating_assumption": "",
        "unavailable_metrics": "",
        "service_data_class": "",
        "cost_data_class": "",
        "coverage_data_class": "",
    }


def _scenarios(summary) -> list[str]:
    present = set(summary["scenario"])
    return [name for name in SCENARIO_NAMES if name in present]


def _performance_row(frame, scenario, strategy, metric):
    subset = frame[(frame["scenario"] == scenario) & (frame["strategy_id"] == strategy) & (frame["metric"] == metric)]
    if len(subset) != 1:
        raise ProjectError(f"strategy_performance is missing {scenario}/{strategy}/{metric}")
    return subset.iloc[0]


def _cost_row(frame, scenario, strategy, metric):
    subset = frame[(frame["scenario"] == scenario) & (frame["strategy_id"] == strategy) & (frame["metric"] == metric)]
    if len(subset) != 1:
        raise ProjectError(f"strategy_cost_comparison is missing {scenario}/{strategy}/{metric}")
    return subset.iloc[0]


def _break_even_row(frame, scenario, strategy):
    subset = frame[(frame["scenario"] == scenario) & (frame["strategy_id"] == strategy) & frame["base_case"].map(_is_true)]
    if len(subset) != 1:
        raise ProjectError(f"break_even_analysis is missing the base case for {scenario}/{strategy}")
    return subset.iloc[0]


def _is_true(value) -> bool:
    return str(value).strip().lower() in {"true", "1"}


def _num(value, digits: int = 4):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return ""
    if number != number:
        return ""
    return round(number, digits)
