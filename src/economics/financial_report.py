"""Write the Phase 8 financial summary as one self-contained HTML page."""

import html
from pathlib import Path

import pandas as pd

from utils.config import SCENARIO_NAMES, STRATEGY_IDS

SHORT = {"store_anchored": "SA", "zone_based": "ZB", "dynamic_repositioning": "DR"}
def _limits(config) -> list[str]:
    p = config.costs.parameters
    wage = p["driver_hourly_wage_usd"]
    gas = p["gasoline_usd_per_gallon"]
    burden = p["labor_burden_multiplier"].value
    pickers = config.simulation.store_operations.pickers_per_store
    drivers = config.operations.driver_count
    excluded = [item.name for item in config.costs.components if item.method == "not_estimated"]
    return [
        "Every cost is an estimate from simulated activity in synthetic demand scenarios, priced with public benchmarks and labeled "
        "assumptions. It is not the internal cost of Walmart, Publix, Instacart, or any other company.",
        "Assumed revenue is not actual revenue. The delivery fee is an assumed customer charge, a public delivery fee is not an internal "
        "fulfillment cost, and merchant commissions are neither revenue nor cost here.",
        "The basket margin share counts the whole synthetic basket as incremental to the delivery service. Orders that would have been "
        "bought in the store anyway would not add that margin.",
        f"Wages are {wage.reference_period} occupational means for {wage.geography}, across all employers. The labor burden multiplier "
        f"is {burden:g}; 1.0 means wages only, and the BLS ECEC ratio of total compensation to wages is 1.4287.",
        "Vehicle costs are AAA national averages for new personal-use cars. The insurance figure excludes commercial delivery coverage, "
        "so it likely understates insurance.",
        f"Gasoline is {gas.value:g} USD per gallon for {gas.geography}, {gas.reference_period.lower()}, one point of a moving weekly series.",
        f"Labor and vehicles are fixed by the configured staffing: {pickers} pickers per store and {drivers} drivers per strategy. "
        "Break-even volumes keep that staffing and the simulated variable cost per order. Volumes above the simulated capacity would "
        "need more pickers or drivers, which raises fixed cost.",
        f"Not estimated and excluded from every total: {', '.join(excluded) or 'none'}. Totals understate full operating cost by "
        "those amounts.",
    ]


def write_financial_summary(path: Path, config, runs: pd.DataFrame, breakdown: pd.DataFrame, break_even: pd.DataFrame) -> None:
    costs = config.costs
    scenarios = [name for name in SCENARIO_NAMES if name in set(runs["scenario"])]
    means = runs.groupby(["scenario", "strategy_id"]).mean(numeric_only=True)
    base = break_even[break_even["base_case"]].set_index(["scenario", "strategy_id"])
    not_estimated = [item.name for item in costs.components if item.method == "not_estimated"]
    p = costs.parameters
    parts = [
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>",
        "<title>Phase 8 financial summary</title>",
        "<style>body{font-family:Arial,Helvetica,sans-serif;margin:24px;color:#222;max-width:1200px}"
        "table{border-collapse:collapse;margin:8px 0 20px;font-size:13px}th,td{border:1px solid #bbb;padding:4px 8px;text-align:right}"
        "th{background:#eef2f6}td.l,th.l{text-align:left}.label{background:#fff4d6;border:1px solid #e0b84a;padding:10px;margin-bottom:16px}"
        "h2{margin-top:28px}.small{font-size:12px;color:#555}</style></head><body>",
        "<h1>Operating cost and financial model, Buckhead study area</h1>",
        "<div class='label'><b>Simulation estimates with assumed revenue.</b> Costs combine simulated Phase 7 activity "
        f"({int(runs['replication'].nunique())} replications per scenario and strategy) with sourced public benchmarks and labeled assumptions "
        "from config/costs.yaml. Revenue figures are assumptions, not actual revenue. No figure is a company's internal cost. "
        f"Not estimated and excluded from totals: {html.escape(', '.join(not_estimated) or 'none')}.</div>",
        "<h2>Base case by scenario and strategy</h2>",
        f"<p class='small'>Replication means. Revenue assumption: {p['delivery_fee_usd_per_order'].value:g} USD fee per completed order plus "
        f"{p['basket_margin_share'].value:g} of the synthetic delivered basket. Monthly cost uses {p['operating_days_per_month'].value:g} operating days.</p>",
        _base_table(scenarios, means, base),
        "<h2>Daily cost by component</h2>",
        "<p class='small'>Mean USD per day. Columns are SA store-anchored, ZB zone-based, DR dynamic repositioning.</p>",
    ]
    for scenario in scenarios:
        parts.append(f"<h3>{html.escape(scenario)} demand</h3>")
        parts.append(_component_table(breakdown[breakdown["scenario"] == scenario]))
    parts.append("<h2>Break-even completed orders per day</h2>")
    parts.append(
        "<p class='small'>Each cell shows SA / ZB / DR. A dash means the assumed revenue per order does not cover the variable cost per order. "
        "The base case is in bold. Compare with the simulated completed orders in the first table.</p>"
    )
    for scenario in scenarios:
        parts.append(f"<h3>{html.escape(scenario)} demand</h3>")
        parts.append(_break_even_table(break_even[break_even["scenario"] == scenario], costs))
    parts.append("<h2>Parameters</h2>")
    parts.append(_parameter_table(costs))
    parts.append("<h2>Sources</h2>")
    parts.append(_source_table(config, costs))
    parts.append("<h2>Limits</h2><ul>" + "".join(f"<li>{html.escape(item)}</li>" for item in _limits(config)) + "</ul>")
    parts.append("</body></html>")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(parts), encoding="utf-8")


def _base_table(scenarios, means, base) -> str:
    columns = [
        ("orders_received", "Orders received", 1),
        ("orders_completed", "Orders completed", 1),
        ("total_operating_cost_usd", "Daily cost", 0),
        ("monthly_operating_cost_usd", "Monthly cost", 0),
        ("cost_per_received_order_usd", "Cost per received order", 2),
        ("cost_per_completed_order_usd", "Cost per completed order", 2),
        ("driver_labor_cost_usd", "Driver labor", 0),
        ("picker_labor_cost_usd", "Picker labor", 0),
        ("fuel_cost_usd", "Fuel", 0),
        ("vehicle_cost_usd", "Vehicle", 0),
        ("driver_miles", "Miles", 0),
        ("operating_cost_per_mile_usd", "Cost per mile", 2),
        ("assumed_revenue_per_completed_order_usd", "Assumed revenue per order", 2),
        ("variable_cost_per_completed_order_usd", "Variable cost per order", 2),
        ("contribution_per_completed_order_usd", "Contribution per order", 2),
    ]
    head = "<tr><th class='l'>Scenario</th><th class='l'>Strategy</th>" + "".join(f"<th>{html.escape(label)}</th>" for _key, label, _digits in columns)
    head += "<th>Break-even orders per day</th><th class='l'>Status</th></tr>"
    rows = []
    for scenario in scenarios:
        for strategy in STRATEGY_IDS:
            if (scenario, strategy) not in means.index:
                continue
            values = means.loc[(scenario, strategy)]
            cells = "".join(f"<td>{_fmt(values[key], digits)}</td>" for key, _label, digits in columns)
            point = base.loc[(scenario, strategy)]
            rows.append(
                f"<tr><td class='l'>{scenario}</td><td class='l'>{strategy}</td>{cells}"
                f"<td>{_fmt(point['break_even_completed_orders_per_day'], 1)}</td><td class='l'>{html.escape(str(point['break_even_status']))}</td></tr>"
            )
    return "<table>" + head + "".join(rows) + "</table>"


def _component_table(frame: pd.DataFrame) -> str:
    head = "<tr><th class='l'>Category</th><th class='l'>Component</th><th class='l'>Basis</th>" + "".join(f"<th>{SHORT[item]}</th>" for item in STRATEGY_IDS) + "</tr>"
    rows = []
    for component, group in frame.groupby("component", sort=False):
        first = group.iloc[0]
        by_strategy = group.set_index("strategy_id")
        if first["method"] == "not_estimated":
            cells = "".join("<td>not estimated</td>" for _item in STRATEGY_IDS)
        else:
            cells = "".join(f"<td>{_fmt(by_strategy.loc[item, 'daily_cost_mean_usd'], 0)}</td>" for item in STRATEGY_IDS)
        basis = first["parameter_bases"] if isinstance(first["parameter_bases"], str) else ""
        label = ", ".join(sorted({part.split("=")[1] for part in basis.split(";") if "=" in part})) or first["method"]
        weight = " style='font-weight:bold'" if component == "total_estimated_operating_cost" else ""
        rows.append(
            f"<tr{weight}><td class='l'>{html.escape(str(first['category']))}</td><td class='l'>{html.escape(component)}</td>"
            f"<td class='l'>{html.escape(label)}</td>{cells}</tr>"
        )
    return "<table>" + head + "".join(rows) + "</table>"


def _break_even_table(frame: pd.DataFrame, costs) -> str:
    fees = costs.sensitivity["delivery_fee_usd_per_order"]
    shares = costs.sensitivity["basket_margin_share"]
    head = "<tr><th class='l'>Basket margin share \\ fee (USD)</th>" + "".join(f"<th>{fee:g}</th>" for fee in fees) + "</tr>"
    rows = []
    for share in shares:
        cells = []
        for fee in fees:
            subset = frame[(frame["delivery_fee_usd_per_order"] == fee) & (frame["basket_margin_share"] == share)].set_index("strategy_id")
            text = " / ".join(_fmt(subset.loc[item, "break_even_completed_orders_per_day"], 0) for item in STRATEGY_IDS)
            bold = bool(subset["base_case"].any())
            cells.append(f"<td>{'<b>' if bold else ''}{text}{'</b>' if bold else ''}</td>")
        rows.append(f"<tr><th class='l'>{share:g}</th>{''.join(cells)}</tr>")
    return "<table>" + head + "".join(rows) + "</table>"


def _parameter_table(costs) -> str:
    head = "<tr>" + "".join(
        f"<th class='l'>{label}</th>" for label in ("Parameter", "Value", "Unit", "Basis", "Source", "Series or detail", "Period", "Geography", "Note")
    ) + "</tr>"
    rows = []
    for item in costs.parameters.values():
        cells = (item.name, f"{item.value:g}", item.unit, item.basis, item.source_id or "", item.source_detail or "", item.reference_period or "", item.geography or "", item.note)
        rows.append("<tr>" + "".join(f"<td class='l'>{html.escape(' '.join(str(cell).split()))}</td>" for cell in cells) + "</tr>")
    return "<table>" + head + "".join(rows) + "</table>"


def _source_table(config, costs) -> str:
    used = sorted({item.source_id for item in costs.parameters.values() if item.source_id} | {"bls_ecec"})
    head = "<tr>" + "".join(f"<th class='l'>{label}</th>" for label in ("Id", "Dataset", "Organization", "Accessed", "Data year", "Coverage", "URL")) + "</tr>"
    rows = []
    for dataset_id in used:
        record = config.data_sources.dataset(dataset_id)
        url = html.escape(record.source_url or "")
        cells = [record.id, record.dataset_name, record.source_organization, record.date_accessed or "", record.data_year or "", record.geographic_coverage]
        rows.append(
            "<tr>" + "".join(f"<td class='l'>{html.escape(' '.join(str(cell).split()))}</td>" for cell in cells) + f"<td class='l'><a href='{url}'>{url}</a></td></tr>"
        )
    return "<table>" + head + "".join(rows) + "</table>"


def _fmt(value, digits: int) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "-"
    if number != number:
        return "-"
    return f"{number:,.{digits}f}"
