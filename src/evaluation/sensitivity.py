"""Summaries for the Phase 10 experiments.

Means, sample standard deviations, and 95 percent t intervals describe the
replications. A paired interval is reported when the same replication index
was run at the baseline and at the level. The intervals are not adjusted for
the number of factors, and they are not a claim of a family-wise test.
"""

import math

import pandas as pd

from economics.cost_model import break_even_orders
from simulation.phase7 import _interval
from utils.exceptions import ProjectError

RUN_METRICS = (
    "sla_share_of_received",
    "orders_completed",
    "orders_unserved",
    "mean_fulfillment_minutes",
    "p90_fulfillment_minutes",
    "driver_utilization_share",
    "picker_utilization_share",
    "orders_per_driver_hour",
    "cost_per_completed_order_usd",
    "total_operating_cost_usd",
    "household_coverage_share",
)
METRIC_CLASS = {
    "sla_share_of_received": "simulated_result",
    "orders_completed": "simulated_result",
    "orders_unserved": "simulated_result",
    "mean_fulfillment_minutes": "simulated_result",
    "p90_fulfillment_minutes": "simulated_result",
    "driver_utilization_share": "simulated_result",
    "picker_utilization_share": "simulated_result",
    "orders_per_driver_hour": "simulated_result",
    "cost_per_completed_order_usd": "estimated_value",
    "total_operating_cost_usd": "estimated_value",
    "household_coverage_share": "derived",
    "break_even_completed_orders_per_day": "estimated_value",
}


def aggregate(observations: pd.DataFrame, costs) -> pd.DataFrame:
    """One row per factor, level, strategy, and metric."""
    counts = observations.groupby(["factor", "level", "strategy_id"])["replication"].nunique()
    if counts.empty or int(counts.min()) < 2:
        raise ProjectError("each experiment level needs at least two replications")
    rows = []
    for (factor, level, strategy), group in observations.groupby(["factor", "level", "strategy_id"], sort=False):
        baseline_name = str(group["baseline_level"].iloc[0])
        baseline = observations[
            (observations["factor"] == factor)
            & (observations["level"] == baseline_name)
            & (observations["strategy_id"] == strategy)
        ]
        shared = {
            "factor": factor,
            "level": level,
            "level_value": group["level_value"].iloc[0],
            "unit": group["unit"].iloc[0],
            "baseline_level": baseline_name,
            "is_baseline": level == baseline_name,
            "strategy_id": strategy,
            "replications": int(group["replication"].nunique()),
            "basis": group["basis"].iloc[0],
            "solver_seconds_mean": _mean(group["solver_seconds"]),
            "rounds": int(pd.to_numeric(group["rounds"], errors="coerce").sum()),
            "rounds_not_optimal": int(pd.to_numeric(group["rounds_not_optimal"], errors="coerce").sum()),
            "runtime_seconds": round(float(pd.to_numeric(group["runtime_seconds"], errors="coerce").sum()), 2),
        }
        for metric in RUN_METRICS:
            rows.append({**shared, **_metric_row(group, baseline, metric, level == baseline_name)})
        estimate, base_estimate = _break_even(group, costs), _break_even(baseline, costs)
        rows.append(
            {
                **shared,
                "metric": "break_even_completed_orders_per_day",
                "mean": _round(estimate, 1),
                "std": "",
                "ci95_low": "",
                "ci95_high": "",
                "baseline_mean": _round(base_estimate, 1),
                "difference_from_baseline": "" if level == baseline_name or estimate is None or base_estimate is None else round(estimate - base_estimate, 1),
                "paired_difference_mean": "",
                "paired_difference_ci95_low": "",
                "paired_difference_ci95_high": "",
                "data_class": METRIC_CLASS["break_even_completed_orders_per_day"],
            }
        )
    return pd.DataFrame(rows)


def rank_impacts(results: pd.DataFrame, metric: str) -> pd.DataFrame:
    """Largest absolute change from the baseline mean, by factor and strategy."""
    subset = results[results["metric"] == metric]
    rows = []
    for (factor, strategy), group in subset.groupby(["factor", "strategy_id"], sort=False):
        changes = pd.to_numeric(group["difference_from_baseline"], errors="coerce").dropna()
        if changes.empty:
            continue
        position = changes.abs().idxmax()
        chosen = group.loc[position]
        rows.append(
            {
                "factor": factor,
                "strategy_id": strategy,
                "metric": metric,
                "level": chosen["level"],
                "level_value": chosen["level_value"],
                "baseline_mean": chosen["baseline_mean"],
                "level_mean": chosen["mean"],
                "difference_from_baseline": chosen["difference_from_baseline"],
                "absolute_difference": round(abs(float(chosen["difference_from_baseline"])), 4),
                "paired_difference_ci95_low": chosen["paired_difference_ci95_low"],
                "paired_difference_ci95_high": chosen["paired_difference_ci95_high"],
                "interval_excludes_zero": _excludes_zero(chosen["paired_difference_ci95_low"], chosen["paired_difference_ci95_high"]),
            }
        )
    ranked = pd.DataFrame(rows)
    if ranked.empty:
        return ranked
    return ranked.sort_values(["strategy_id", "absolute_difference"], ascending=[True, False])


def select_optimization(results: pd.DataFrame, sla_rule: float) -> pd.DataFrame:
    """Pick a grid point per strategy without treating it as a global optimum.

    A feasible point meets the SLA rule. The selected feasible point has the
    lowest cost per completed order. If none is feasible, the highest SLA
    point is reported and marked infeasible. Ties break toward the lower cost,
    then the baseline.
    """
    rows = []
    for strategy, group in results.groupby("strategy_id", sort=False):
        work = group.copy()
        work["sla"] = pd.to_numeric(work["sla_share_of_received"], errors="coerce")
        work["cost"] = pd.to_numeric(work["cost_per_completed_order_usd"], errors="coerce")
        feasible = work[work["sla"] >= sla_rule - 1e-12]
        rule = "lowest_cost_among_points_meeting_the_sla_rule" if not feasible.empty else "no_grid_point_meets_the_sla_rule"
        pool = feasible if not feasible.empty else work
        pool = pool.sort_values(["cost", "is_baseline"], ascending=[True, False])
        if rule.startswith("no_grid"):
            pool = work.sort_values(["sla", "cost"], ascending=[False, True])
        selected = pool.iloc[0]
        baseline = work[work["is_baseline"]].iloc[0]
        for _, point in work.iterrows():
            rows.append(
                {
                    **point.to_dict(),
                    "sla_share_rule": sla_rule,
                    "meets_sla_rule": bool(point["sla"] >= sla_rule - 1e-12),
                    "selected": point["pickers_per_store"] == selected["pickers_per_store"] and point["driver_count"] == selected["driver_count"],
                    "selection_rule": rule,
                    "sla_difference_vs_baseline": round(float(point["sla"] - baseline["sla"]), 4),
                    "cost_difference_vs_baseline_usd": round(float(point["cost"] - baseline["cost"]), 4),
                    "baseline_cost_is_lower": bool(baseline["cost"] < point["cost"] - 1e-9),
                    "baseline_sla_is_higher": bool(baseline["sla"] > point["sla"] + 1e-12),
                }
            )
    return pd.DataFrame(rows)


def _metric_row(group, baseline, metric: str, is_baseline: bool) -> dict:
    values = _numeric(group, metric)
    base = _numeric(baseline, metric)
    low, high = _interval(values.to_numpy(dtype=float)) if values.size else ("", "")
    paired = _paired(group, baseline, metric)
    paired_low, paired_high = _interval(paired.to_numpy(dtype=float)) if paired.size else ("", "")
    mean = _mean(values)
    base_mean = _mean(base)
    difference = "" if is_baseline or mean is None or base_mean is None else round(mean - base_mean, 4)
    return {
        "metric": metric,
        "mean": "" if mean is None else round(mean, 4),
        "std": "" if values.size < 2 else round(float(values.std(ddof=1)), 4),
        "ci95_low": low,
        "ci95_high": high,
        "baseline_mean": "" if base_mean is None else round(base_mean, 4),
        "difference_from_baseline": difference,
        "paired_difference_mean": "" if paired.size == 0 or is_baseline else round(float(paired.mean()), 4),
        "paired_difference_ci95_low": "" if is_baseline else paired_low,
        "paired_difference_ci95_high": "" if is_baseline else paired_high,
        "data_class": METRIC_CLASS[metric],
    }


def _break_even(group, costs):
    completed = _mean(_numeric(group, "orders_completed"))
    if completed is None or completed <= 0:
        return None
    fixed = _mean(_numeric(group, "fixed_cost_usd"))
    total = _mean(_numeric(group, "total_operating_cost_usd"))
    basket = _mean(_numeric(group, "basket_value_delivered_usd"))
    if fixed is None or total is None or basket is None:
        return None
    variable = (total - fixed) / completed
    revenue = costs.value("delivery_fee_usd_per_order") + costs.value("basket_margin_share") * (basket / completed)
    return break_even_orders(fixed, revenue, variable)


def _paired(group, baseline, metric: str) -> pd.Series:
    left = group.assign(_value=pd.to_numeric(group[metric], errors="coerce")).set_index("replication")["_value"]
    right = baseline.assign(_value=pd.to_numeric(baseline[metric], errors="coerce")).set_index("replication")["_value"]
    return (left - right.reindex(left.index)).dropna()


def _numeric(frame, column) -> pd.Series:
    if column not in frame:
        return pd.Series(dtype=float)
    return pd.to_numeric(frame[column], errors="coerce").dropna()


def _mean(values) -> float | None:
    if isinstance(values, pd.Series):
        values = values.dropna()
        if values.empty:
            return None
        return float(values.mean())
    try:
        number = float(values)
    except (TypeError, ValueError):
        return None
    if math.isnan(number):
        return None
    return number


def _round(value, digits: int):
    return "" if value is None else round(float(value), digits)


def _excludes_zero(low, high) -> str:
    try:
        return str(float(low) > 0 or float(high) < 0)
    except (TypeError, ValueError):
        return ""
