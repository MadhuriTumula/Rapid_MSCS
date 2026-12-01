"""Write the Phase 9 comparison report from the comparison table."""

from pathlib import Path

DISPLAY = {
    "store_anchored": "Store-anchored",
    "zone_based": "Zone-based",
    "dynamic_repositioning": "Dynamic repositioning",
    "retailer_operated": "Retailer-operated reference",
    "third_party_delivery": "Third-party reference",
}
STRATEGY_ORDER = (
    "store_anchored",
    "zone_based",
    "dynamic_repositioning",
    "retailer_operated",
    "third_party_delivery",
)


def write_comparison_report(path: Path, table, comparison, assigned_households: int, households: int) -> None:
    """Markdown report. Every number is read from ``table``."""
    scenarios = list(dict.fromkeys(table["scenario"]))
    lines = [
        "# Strategy comparison",
        "",
        "This comparison uses the same Phase 7 demand scenarios, the same Phase 4 road network, and the same delivery-time target for every row. "
        "The three simulated strategies are the Phase 7 service results and the Phase 8 cost results. "
        "The retailer-operated and third-party rows are references. They are not measurements from a retailer or a delivery platform.",
        "",
        comparison.note.strip(),
        "",
        f"Household coverage is the Phase 4 assignment: {assigned_households:,} of {households:,} synthetic households. "
        "Driver strategy does not change that share. Population coverage is the area-weighted estimate inside the road corridor, not the share of the neighborhood outline.",
        "",
        "Average delivery time is minutes from order arrival to drop-off. SLA attainment is the share of received orders delivered inside the configured target.",
        "",
    ]
    for scenario in scenarios:
        lines.append(f"## {scenario.capitalize()} demand")
        lines.append("")
        lines.append(_table(table[table["scenario"] == scenario]))
        lines.append("")
        lines.extend(_scenario_notes(table[table["scenario"] == scenario]))
        lines.append("")
    lines.extend(
        [
            "## How the references differ",
            "",
            comparison.retailer_operated.note.strip(),
            "",
            f"The employee labor burden is {comparison.retailer_operated.labor_burden_multiplier:g} "
            f"({comparison.retailer_operated.labor_burden_basis}"
            + (f", {comparison.retailer_operated.labor_burden_source_id}" if comparison.retailer_operated.labor_burden_source_id else "")
            + "). "
            + comparison.retailer_operated.labor_burden_detail.strip(),
            "",
            comparison.third_party_delivery.note.strip(),
            "",
            "The partner payment equals the assumed customer delivery fee in `config/costs.yaml`. "
            "That fee is passed through, so it is both assumed revenue and an assumed cost, and it cancels in the break-even. "
            "Retained revenue is the assumed basket-margin share. No merchant commission is added.",
            "",
            "## Limits",
            "",
            "- The simulated strategies share orders within each replication. Their differences are operating rules, not different demand.",
            "- Cost and break-even use the Phase 8 parameter set. Revenue is assumed. A public delivery fee is not an internal cost.",
            "- The retailer reference is the reused simulation with a different labor burden. Equal service figures are equal because the operation was not re-simulated.",
            "- Third-party service metrics are unavailable because no study-area measurement was retrieved. Its cost and break-even are counterfactuals on the named strategy's completed orders.",
            "- Order staging, store overhead, dispatch technology, administrative overhead, and customer support stay out of every cost, as in Phase 8.",
            "- Coverage is household assignment. It is not evidence that a platform serves the same households.",
            "",
        ]
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def _table(frame) -> str:
    header = (
        "| Strategy | Completed | Unserved | Avg delivery (min) | P90 (min) | SLA | Driver utilization | Orders per driver-hour | "
        "Cost per completed order | Coverage | Break-even orders/day |"
    )
    rule = "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"
    rows = [header, rule]
    indexed = frame.set_index("strategy_id")
    for strategy in STRATEGY_ORDER:
        if strategy not in indexed.index:
            continue
        row = indexed.loc[strategy]
        rows.append(
            "| "
            + " | ".join(
                [
                    DISPLAY[strategy],
                    _cell(row["completed_orders"], 1),
                    _cell(row["unserved_orders"], 1),
                    _cell(row["average_delivery_time_minutes"], 2),
                    _cell(row["delivery_time_p90_minutes"], 2),
                    _share(row["sla_attainment"]),
                    _share(row["driver_utilization"]),
                    _cell(row["orders_per_driver_hour"], 2),
                    _money(row["cost_per_completed_order_usd"]),
                    _cell(row["coverage_percentage"], 2) + "%" if _present(row["coverage_percentage"]) else "unavailable",
                    _cell(row["break_even_completed_orders_per_day"], 1),
                ]
            )
            + " |"
        )
    return "\n".join(rows)


def _scenario_notes(frame) -> list[str]:
    simulated = frame[frame["strategy_role"] == "simulated_strategy"].set_index("strategy_id")
    notes = []
    costs = simulated["cost_per_completed_order_usd"].astype(float)
    cheapest = costs.idxmin()
    dearest = costs.idxmax()
    spread = float(costs.max() - costs.min())
    sla = simulated["sla_attainment"].astype(float)
    notes.append(
        f"Among the simulated strategies, {DISPLAY[cheapest]} has the lowest cost per completed order and "
        f"{DISPLAY[dearest]} the highest, a spread of ${spread:.2f}. "
        f"SLA attainment runs from {_share(sla.min())} to {_share(sla.max())}."
    )
    picker = simulated["picker_utilization"].astype(float)
    wait = simulated["mean_order_wait_minutes"].astype(float)
    if picker.nunique() == 1 and wait.nunique() == 1:
        workload = f"Picker utilization is {_share(picker.iloc[0])} and the mean wait for a picker is {wait.iloc[0]:.1f} minutes"
    else:
        workload = (
            f"Picker utilization runs from {_share(picker.min())} to {_share(picker.max())} and the mean wait for a picker "
            f"runs from {wait.min():.1f} to {wait.max():.1f} minutes"
        )
    notes.append(workload + ", across the simulated strategies, which share the orders.")
    for strategy, label in (("retailer_operated", "retailer-operated reference"), ("third_party_delivery", "third-party reference")):
        row = frame[frame["strategy_id"] == strategy].iloc[0]
        cost = _money(row["cost_per_completed_order_usd"])
        diff = row["cost_paired_diff_vs_store_anchored_usd"]
        direction = "above" if float(diff) > 0 else "below"
        notes.append(
            f"The {label} costs {cost} per completed order, ${abs(float(diff)):.2f} {direction} the store-anchored estimate. "
            f"Its cost basis is {row['cost_availability'].replace('_', ' ')}."
        )
    return notes


def _present(value) -> bool:
    return not (value == "" or value is None)


def _cell(value, digits: int) -> str:
    if not _present(value):
        return "unavailable"
    return f"{float(value):,.{digits}f}"


def _money(value) -> str:
    if not _present(value):
        return "unavailable"
    return f"${float(value):,.2f}"


def _share(value) -> str:
    if not _present(value):
        return "unavailable"
    return f"{float(value) * 100:.1f}%"
