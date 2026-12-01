"""Write the Phase 10 experiment summary from the result tables."""

import pandas as pd

from evaluation.sensitivity import _excludes_zero


def render_summary(config, results, impacts, search, observed, runtime) -> str:
    """Markdown summary. Numbers come from the result tables."""
    experiments = config.experiments
    lines = [
        "# Sensitivity analysis and staffing search",
        "",
        experiments.note.strip(),
        "",
        f"The experiment scenario is {experiments.scenario}. Each simulated case uses {experiments.replications} replications "
        f"and seed {experiments.random_seed}. Strategies in a replication share orders and pick durations. "
        f"Wall-clock seconds: {runtime:.1f}.",
        "",
        "## Parameter levels",
        "",
        "| Factor | Baseline | Low | Medium | High | Method |",
        "|---|---|---:|---:|---:|---|",
    ]
    for factor in experiments.factors.values():
        lines.append(
            f"| {factor.name} | {factor.baseline_level} ({factor.baseline_value:g}) | "
            f"{_shown(factor.levels['low'])} | {_shown(factor.levels['medium'])} | {_shown(factor.levels['high'])} | {factor.method} |"
            if _numeric(factor.baseline_value)
            else f"| {factor.name} | {factor.baseline_level} ({factor.baseline_value}) | "
            f"{factor.levels['low']} | {factor.levels['medium']} | {factor.levels['high']} | {factor.method} |"
        )
    lines.extend(["", "## What moves the results", ""])
    lines.extend(_impact_lines(impacts, "sla_share_of_received", "SLA share"))
    lines.append("")
    lines.extend(_impact_lines(impacts, "cost_per_completed_order_usd", "cost per completed order"))
    lines.extend(["", "## Bottlenecks", ""])
    lines.extend(_bottlenecks(results))
    lines.extend(["", "## Minimum viable demand", ""])
    lines.extend(_viable(results))
    lines.extend(["", "## Staffing search", ""])
    lines.append(experiments.optimization.note.strip())
    lines.append("")
    lines.extend(_search_lines(search))
    lines.extend(["", "## Solver", ""])
    rounds = int(pd.to_numeric(observed["rounds"], errors="coerce").sum())
    missed = int(pd.to_numeric(observed["rounds_not_optimal"], errors="coerce").sum())
    solver = float(pd.to_numeric(observed["solver_seconds"], errors="coerce").sum())
    lines.append(
        f"The experiments solved {rounds:,} dispatch rounds in {solver:.1f} solver-seconds. "
        f"{missed:,} rounds were not optimal."
    )
    lines.extend(
        [
            "",
            "## Limits",
            "",
            "- One parameter moves at a time, so interactions are not measured. The staffing search is the exception, and it covers only the listed picker and driver counts.",
            "- A 95 percent t interval that excludes zero is run-to-run uncertainty for that comparison. Intervals are not adjusted for the number of factors.",
            "- The search does not prove a global optimum. A selected point can cost more than the baseline.",
            "- Wage and fuel levels other than the baseline are sensitivity bounds, not new sourced prices.",
            "- No fifth store was added. Batch size cannot exceed 3 orders.",
            "- Travel-time results are copied from the baseline when Phase 4 household coverage is the same at every listed threshold.",
            "- Revenue remains the Phase 8 assumption. Unestimated overhead stays out of cost.",
            "",
        ]
    )
    return "\n".join(lines)


def _impact_lines(impacts, metric: str, label: str) -> list[str]:
    subset = impacts[impacts["metric"] == metric]
    lines = [f"Largest changes in {label}, by strategy:"]
    if subset.empty:
        return lines + ["- No comparable levels were available."]
    for strategy, group in subset.groupby("strategy_id", sort=False):
        top = group.head(3)
        pieces = []
        for row in top.itertuples(index=False):
            interval = ""
            if _excludes_zero(row.paired_difference_ci95_low, row.paired_difference_ci95_high) == "True":
                interval = "; paired interval excludes zero"
            elif row.paired_difference_ci95_low != "" and not pd.isna(row.paired_difference_ci95_low):
                interval = "; paired interval includes zero"
            pieces.append(f"{row.factor} at {row.level} ({_signed(row.difference_from_baseline)}{interval})")
        lines.append(f"- {strategy}: " + "; ".join(pieces) + ".")
    return lines


def _bottlenecks(results) -> list[str]:
    lines = []
    picker = _baseline(results, "picking_capacity", "picker_utilization_share")
    if picker is not None:
        lines.append(f"Baseline picker utilization is {_pct(picker)} of staffed picker hours.")
    staging = results[(results["factor"] == "store_capacity") & (results["metric"] == "sla_share_of_received") & (~results["is_baseline"])]
    if not staging.empty:
        change = pd.to_numeric(staging["difference_from_baseline"], errors="coerce").abs().max()
        lines.append(f"Changing staging slots moves the SLA share by at most {change:.4f}.")
    picking = results[(results["factor"] == "picking_capacity") & (results["metric"] == "sla_share_of_received") & (~results["is_baseline"])]
    if not picking.empty:
        change = pd.to_numeric(picking["difference_from_baseline"], errors="coerce")
        lines.append(
            f"Changing pickers per store moves the SLA share by {change.min():.4f} to {change.max():.4f} relative to the baseline."
        )
    if not lines:
        lines.append("The baseline activity did not identify a single binding resource.")
    return lines


def _viable(results) -> list[str]:
    lines = []
    subset = results[(results["factor"] == "daily_order_volume") & (results["is_baseline"]) & (results["metric"].isin(["orders_completed", "break_even_completed_orders_per_day"]))]
    for strategy, group in subset.groupby("strategy_id", sort=False):
        completed = _metric(group, "orders_completed")
        needed = _metric(group, "break_even_completed_orders_per_day")
        if completed is None or needed is None:
            lines.append(f"- {strategy}: break-even could not be computed.")
            continue
        state = "above" if completed >= needed else "below"
        lines.append(
            f"- {strategy}: the baseline completes {completed:.1f} orders a day, {state} the break-even of {needed:.1f} completed orders. "
            "Break-even uses the assumed delivery fee and basket margin."
        )
    return lines or ["Break-even was not available."]


def _search_lines(search) -> list[str]:
    lines = []
    chosen = search[search["selected"]]
    for row in chosen.itertuples(index=False):
        feasible = "meets" if row.meets_sla_rule else "does not meet"
        lines.append(
            f"- {row.strategy_id}: the reported point is {int(row.pickers_per_store)} pickers and {int(row.driver_count)} drivers. "
            f"It {feasible} the SLA rule of {_pct(row.sla_share_rule)}. "
            f"SLA is {_pct(row.sla_share_of_received)} ({_signed(row.sla_difference_vs_baseline)} versus the baseline) and "
            f"cost per completed order is ${row.cost_per_completed_order_usd:.2f} ({_signed(row.cost_difference_vs_baseline_usd)} USD versus the baseline). "
            f"Rule: {row.selection_rule.replace('_', ' ')}."
        )
        same_staff = search[(search["strategy_id"] == row.strategy_id) & (search["pickers_per_store"] == row.pickers_per_store)]
        best_sla = same_staff.loc[same_staff["sla_share_of_received"].astype(float).idxmax()]
        if int(best_sla["driver_count"]) != int(row.driver_count):
            lines.append(
                f"  At {int(row.pickers_per_store)} pickers, {int(best_sla['driver_count'])} drivers reaches "
                f"{_pct(best_sla['sla_share_of_received'])} SLA at ${float(best_sla['cost_per_completed_order_usd']):.2f} per completed order. "
                "The reported point is the lowest cost among points that meet the rule, not the highest SLA."
            )
    return lines or ["The staffing search produced no rows."]


def _baseline(results, factor, metric):
    rows = results[(results["factor"] == factor) & (results["is_baseline"]) & (results["metric"] == metric) & (results["strategy_id"] == "store_anchored")]
    if rows.empty:
        return None
    return float(rows.iloc[0]["mean"])


def _metric(group, name):
    rows = group[group["metric"] == name]
    if rows.empty or rows.iloc[0]["mean"] == "" or pd.isna(rows.iloc[0]["mean"]):
        return None
    return float(rows.iloc[0]["mean"])


def _shown(value) -> str:
    return f"{value:g}" if _numeric(value) else str(value)


def _numeric(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _pct(value) -> str:
    return f"{float(value) * 100:.1f}%"


def _signed(value) -> str:
    number = float(value)
    return f"{number:+.4f}" if abs(number) < 50 else f"{number:+.2f}"
