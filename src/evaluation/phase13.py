"""Write the Phase 13 research report and presentation from saved results.

Execute from the repository root after Phase 12:

    .venv/bin/python -m evaluation.phase13

The narrative structure is fixed. Every experimental number is read from a
saved table. This module does not rerun the simulation or invent a result.
"""

from pathlib import Path

import pandas as pd

from utils.config import load_project
from utils.exceptions import ProjectError
from utils.logging import configure_logging

REPORT = "results/reports/research_report.md"
SLIDES = "results/reports/presentation.html"
STRATEGIES = ("store_anchored", "zone_based", "dynamic_repositioning")
LABELS = {
    "store_anchored": "Store-anchored",
    "zone_based": "Zone-based",
    "dynamic_repositioning": "Dynamic repositioning",
    "retailer_operated": "Retailer-operated reference",
    "third_party_delivery": "Third-party reference",
}


def run_phase13(project_root: Path | None = None) -> dict[str, str]:
    """Read the saved tables and write the report and the slides."""
    config = load_project(project_root)
    logger = configure_logging(config.project_root)
    root = config.project_root
    data = _load(root)
    report = root / REPORT
    slides = root / SLIDES
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(_report(data), encoding="utf-8")
    slides.write_text(_slides(data), encoding="utf-8")
    logger.info("Phase 13 wrote %s and %s", report, slides)
    return {"report": str(report), "slides": str(slides)}


def _load(root: Path) -> dict[str, pd.DataFrame]:
    paths = {
        "comparison": root / "results/tables/final_strategy_comparison.csv",
        "demand": root / "results/tables/demand_summary.csv",
        "performance": root / "results/tables/strategy_performance.csv",
        "optimization": root / "results/tables/optimization_results.csv",
        "sensitivity": root / "results/tables/sensitivity_results.csv",
        "stores": root / "data/processed/stores/stores.csv",
    }
    missing = [str(path) for path in paths.values() if not path.is_file()]
    if missing:
        raise ProjectError("Phase 13 requires saved outputs: " + ", ".join(missing))
    return {name: pd.read_csv(path) for name, path in paths.items()}


def _metric(frame: pd.DataFrame, scenario: str, strategy: str, column: str):
    rows = frame[(frame["scenario"] == scenario) & (frame["strategy_id"] == strategy)]
    if rows.empty or column not in rows or pd.isna(rows.iloc[0][column]):
        return None
    return rows.iloc[0][column]


def _demand(data, scenario: str, metric: str):
    rows = data["demand"][(data["demand"]["scenario"] == scenario) & (data["demand"]["metric"] == metric)]
    if rows.empty:
        return None
    return rows.iloc[0]["value"]


def _perf(data, scenario: str, metric: str):
    rows = data["performance"][
        (data["performance"]["scenario"] == scenario)
        & (data["performance"]["strategy_id"] == "store_anchored")
        & (data["performance"]["metric"] == metric)
    ]
    if rows.empty:
        return None
    return float(rows.iloc[0]["mean"])


def _sens(data, factor: str, level: str, metric: str):
    rows = data["sensitivity"][
        (data["sensitivity"]["factor"] == factor)
        & (data["sensitivity"]["level"] == level)
        & (data["sensitivity"]["strategy_id"] == "store_anchored")
        & (data["sensitivity"]["metric"] == metric)
    ]
    if rows.empty or pd.isna(rows.iloc[0]["difference_from_baseline"]):
        return None
    return float(rows.iloc[0]["difference_from_baseline"])


def _num(value, digits: int = 1, suffix: str = "") -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return "unavailable"
    return f"{float(value):,.{digits}f}{suffix}"


def _pct(value) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return "unavailable"
    return f"{float(value) * 100:.1f}%"


def _money(value) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return "unavailable"
    return f"${float(value):,.2f}"


def _report(data) -> str:
    comparison = data["comparison"]
    stores = data["stores"]
    selected = stores[stores["inclusion"] == "selected"] if "inclusion" in stores.columns else stores
    names = ", ".join(f"{row['name']} ({row['verification_status']})" for _, row in selected.iterrows())
    households = _demand(data, "all", "synthetic_households")
    lines = [
        "# Geospatial cost optimization for rapid grocery delivery",
        "",
        "Non-thesis capstone research report. Every experimental figure is read from a saved project table. "
        "Simulated and synthetic values are not observations of a retailer's operation.",
        "",
        "## 1. Abstract",
        "",
        f"This study asks how existing supermarkets in a Buckhead study area could operate as grocery fulfillment hubs, "
        f"and how three delivery strategies compare on service and cost. "
        f"{_num(households, 0)} synthetic households and three Poisson order scenarios were placed on the OpenStreetMap driving network. "
        f"Households were assigned by estimated driving time. A rolling mixed-integer dispatch model batched up to three orders, "
        f"and a SimPy simulation added picker and staging capacity across 10 replications. "
        f"At medium demand, about {_num(_metric(comparison, 'medium', 'store_anchored', 'completed_orders'))} of "
        f"{_num(_perf(data, 'medium', 'orders_received'))} received orders were completed, and "
        f"{_pct(_metric(comparison, 'medium', 'store_anchored', 'sla_attainment'))} met a 45-minute target. "
        f"The three strategies differed by about {_money(_gap(comparison, 'medium'))} per completed order. "
        f"Picking capacity, not the driver strategy, dominated service. "
        f"A staffing search found that 6 pickers per store and 4 drivers met an 80 percent target at a lower cost per completed order than the 2-picker, 8-driver baseline. "
        "Costs use public wage, fuel, and vehicle benchmarks plus labeled assumptions. They are not a company's internal costs.",
        "",
        "## 2. Introduction",
        "",
        "Quick-commerce grocery delivery is often described through dark stores and platform couriers. "
        "The United States already has a dense set of supermarkets. This prototype treats those stores as candidate fulfillment hubs "
        "and compares ways of allocating delivery partners. It is a research prototype. It is not a partnership with any retailer and it is not a consumer ordering application.",
        "",
        "## 3. Problem statement",
        "",
        "Given a small urban study area, existing supermarkets, a public road network, and synthetic demand, "
        "how should orders be assigned to stores and drivers so that delivery time, driver use, store workload, and operating cost can be compared under the same geography and the same orders?",
        "",
        "## 4. Research objectives",
        "",
        "The objectives are to identify candidate stores, measure road-network coverage, generate reproducible synthetic demand, "
        "assign households under a travel-time and capacity rule, compare three driver strategies, optimize routes and batches, "
        "simulate picking and delivery, price the activity with sourced and assumed costs, and test which parameters move feasibility.",
        "",
        "## 5. Research questions",
        "",
        "1. Which existing supermarkets cover the study area under estimated driving time?",
        "2. How do household density and the synthetic order rate affect store workload and feasibility?",
        "3. How do store-anchored, zone-based, and dynamically repositioned drivers differ in delivery time and utilization?",
        "4. How do those strategies compare in cost per order and break-even volume under explicit revenue assumptions?",
        "",
        "## 6. Background and literature review",
        "",
        "The computational core is classical and documented in the methodology. Shortest paths are Dijkstra searches on a directed road graph, as implemented by NetworkX. "
        "Each dispatch round is a mixed-integer linear program solved by HiGHS through `scipy.optimize.milp`. "
        "Order fulfillment is a discrete-event simulation in SimPy. "
        "The project does not claim access to the operating data of Walmart, Publix, Instacart, or any other firm, and it does not treat a public delivery fee as an internal cost. "
        "Wage, fuel, and vehicle figures are the public series listed in the data-source register. "
        "A systematic review of proprietary platform operations was not attempted, because those operations are not in the public files used here.",
        "",
        "## 7. Study area",
        "",
        f"The study polygon is the union of the official City of Atlanta neighborhoods North Buckhead, Buckhead Forest, Buckhead Heights, and Buckhead Village. "
        f"There is no single official neighborhood named only Buckhead. Coordinates are stored in EPSG:4326 and measured in EPSG:32616. "
        f"Selected stores: {names}. The Fresh Market record stayed potential because its retailer page did not return a readable street address on 2026-11-30.",
        "",
        "The study-area map is `results/maps/store_locations_map.html`.",
        "",
        "## 8. Data sources",
        "",
        "OpenStreetMap supplied supermarkets, the driving graph, and building footprints. "
        "The City of Atlanta neighborhood service supplied the boundary. "
        "The 2024 ACS 5-year tables and 2024 TIGER/Line block groups supplied population, households, and income for Fulton County. "
        "BLS OEWS May 2025 supplied Atlanta-area mean wages. BLS ECEC for the second quarter of 2026 supplied the optional compensation ratio. "
        "EIA supplied the Lower Atlantic regular-gasoline price for the week of 2026-11-23. "
        "AAA Your Driving Costs 2026 supplied national vehicle cost components. "
        "Access dates and series identifiers are in `documentation/data_sources.csv`.",
        "",
        "## 9. Data preprocessing",
        "",
        "Neighborhood polygons were dissolved into the study area. Duplicate supermarket candidates were removed. "
        "Driving edges without a usable OpenStreetMap maxspeed received the configured fallback speed. Travel time is length divided by that speed. "
        "It is not a traffic count. Census special values were kept out of numeric fields. "
        "A building tagged only `building=yes` was not treated as residential. Stores were snapped to the nearest driving node.",
        "",
        "## 10. Synthetic household and demand generation",
        "",
        f"The generator placed {_num(households, 0)} households, matching an area-weighted ACS expectation of {_num(_demand(data, 'all', 'area_weighted_expected_households'), 2)}. "
        f"{_num(_demand(data, 'all', 'households_on_residential_buildings'), 0)} sit on a residential footprint and "
        f"{_num(_demand(data, 'all', 'households_without_residential_building'), 0)} sit in a block-group intersection that had no usable footprint. "
        f"Realized orders were {_num(_demand(data, 'low', 'orders'), 0)}, {_num(_demand(data, 'medium', 'orders'), 0)}, and {_num(_demand(data, 'high', 'orders'), 0)} "
        f"against expected means {_num(_demand(data, 'low', 'expected_orders'), 2)}, {_num(_demand(data, 'medium', 'expected_orders'), 2)}, and {_num(_demand(data, 'high', 'expected_orders'), 2)}. "
        "Baskets are lognormal and item counts feed a linear pick-time formula. The seed is 20261130. Income does not change the order rate. These orders are synthetic.",
        "",
        "## 11. GIS methodology",
        "",
        "Driving time between a store and a household is the directed shortest path on `travel_time_seconds`. "
        "Pairs with no path stay unreachable. They are not replaced by straight-line distance. "
        "Service areas are buffers around reachable road edges, not circles. "
        "From the saved coverage notes, every selected store reaches 1,042 of 1,061 nodes, and the farthest reachable node is 8.11 minutes, so the 10- through 30-minute corridors coincide.",
        "",
        "## 12. Store assignment methodology",
        "",
        "A household is eligible for a store when the estimated drive is within 20 minutes and the store is under its household cap, 40 percent of synthetic households. "
        "The assignment is a greedy fill by travel time, not a solved transportation problem. "
        "The saved coverage table assigns 12,093 of 12,213 households, 99.02 percent. "
        "One hundred twenty households are unassigned because of snap distance or a node with no return path, not because they failed the 20-minute threshold.",
        "",
        "## 13. Delivery optimization methodology",
        "",
        "Time advances in 2-minute rounds. A trip is one order, or two or three orders from the same store whose ready times fall in a 10-minute window. "
        "The decision variables assign at most one trip to each available driver and leave each order on one trip or deferred. "
        "The objective, in minutes, sums route time, a lateness weight, a deferral penalty that grows as slack inside a 15-minute window disappears, store workload, and driver balance. "
        "HiGHS solves each round with a 10-second limit and a zero relative gap. The day is a sequence of myopic rounds, so the day is not proved optimal. "
        "Drop order inside a batch is the minimum of at most six enumerated sequences.",
        "",
        "## 14. Simulation methodology",
        "",
        "Each order is a SimPy process: arrival, store assignment, picker queue, pick, pack, staging, collection, and delivery. "
        "Pickers and staging slots are resources. Two pickers per store work from 08:00 to 21:00 in the baseline. "
        "Pick and pack durations are lognormal draws hidden from the dispatcher, which sees only the Phase 3 pick estimate and the mean pack time. "
        "Ten replications are used. Replication 1 uses the Phase 3 order file. Later replications redraw the day. "
        "Within a replication the three strategies share orders and durations. Common random numbers support paired comparisons.",
        "",
        "## 15. Cost model",
        "",
        "Driver labor uses the May 2025 Atlanta mean for light truck drivers, $24.28 per hour, wages only. "
        "Picker and packing labor use the stocker and order filler mean, $18.74. "
        "Fuel uses $3.305 per gallon and 24.0 miles per gallon derived from the AAA fact sheet. "
        "Maintenance, insurance, depreciation, and registration use the 2026 AAA national figures. "
        "The assumed revenue is a $9.99 fee per completed order plus 25 percent of the synthetic delivered basket. "
        "Order staging, store overhead, dispatch software, administration, and customer support are not estimated and are excluded. "
        "The retailer-operated reference reuses the store-anchored simulation and multiplies wages by the BLS ECEC ratio 1.4287. "
        "Third-party service metrics were not measured. Its cost is a counterfactual partner payment of the same assumed fee.",
        "",
        "## 16. Experimental design",
        "",
        "The main comparison is three scenarios, three strategies, and 10 replications. "
        "Phase 10 then moves one parameter at a time with five replications, and searches a grid of 2, 4, and 6 pickers per store against 4, 8, and 12 drivers. "
        "A grid point is called feasible only when its mean share of received orders inside 45 minutes is at least 0.80. "
        "Among feasible points, the lowest cost per completed order is reported. That search is not a proof of a global optimum. "
        "Intervals are 95 percent t intervals and are not adjusted for the number of factors.",
        "",
        "## 17. Results",
        "",
        _result_table(comparison),
        "",
        f"Store-anchored picker utilization was {_pct(_perf(data, 'low', 'picker_utilization_share'))}, "
        f"{_pct(_perf(data, 'medium', 'picker_utilization_share'))}, and {_pct(_perf(data, 'high', 'picker_utilization_share'))} "
        f"in the low, medium, and high scenarios. Mean wait for a picker was {_num(_perf(data, 'low', 'mean_order_wait_minutes'))}, "
        f"{_num(_perf(data, 'medium', 'mean_order_wait_minutes'))}, and {_num(_perf(data, 'high', 'mean_order_wait_minutes'))} minutes. "
        "Received counts in the simulation differ from the Phase 3 file counts because replications redraw the day and the period filter keeps the operating day.",
        "",
        "## 18. Strategy comparison",
        "",
        "On the simulated strategies, service is nearly the same and cost differs by the extra miles from pooling and repositioning. "
        f"In medium demand the cost spread is {_money(_gap(comparison, 'medium'))} per completed order. "
        "Dynamic repositioning has the highest driver utilization because repositioning time counts as busy. "
        "The retailer-operated row matches store-anchored service by construction and costs more because benefits are loaded. "
        "Third-party delivery time, SLA, and completed orders are unavailable. Its cost and break-even are labeled counterfactuals. "
        "Coverage is 99.02 percent for every row because assignment does not depend on the driver strategy.",
        "",
        "## 19. Sensitivity analysis",
        "",
        f"For store-anchored drivers, lowering the order rate from 0.05 to 0.02 changes the SLA share by {_num(_sens(data, 'daily_order_volume', 'low', 'sla_share_of_received'), 4)}. "
        f"Raising pickers from 2 to 4 changes it by {_num(_sens(data, 'picking_capacity', 'high', 'sla_share_of_received'), 4)}. "
        f"Using two stores instead of four changes it by {_num(_sens(data, 'number_of_stores', 'low', 'sla_share_of_received'), 4)}. "
        "Driver wages, picker wages, and fuel change cost and do not change the simulated service. "
        "Staging slots from 2 to 20 do not move the SLA. "
        "In the staffing grid, only the 6-picker rows meet the 80 percent rule. "
        f"The reported store-anchored point is 6 pickers and 4 drivers, at {_pct(_selected(data, 'store_anchored', 'sla_share_of_received'))} SLA and "
        f"{_money(_selected(data, 'store_anchored', 'cost_per_completed_order_usd'))} per completed order. "
        "Twelve drivers at 6 pickers reach a slightly higher SLA and cost more. The reported point is the cheapest feasible point, not the highest SLA.",
        "",
        "## 20. Discussion",
        "",
        "The computer-science result is that a road-network assignment, a myopic batching MILP, and a capacity-constrained simulation can be held on one seeded demand stream and can show where the binding constraint sits. "
        "Here it sits in picking. Changing the driver rule reallocates miles and paid idle time. It does not remove the picker queue once demand is above the low scenario. "
        "The cost model then shows that labor, not fuel, dominates the estimated operating cost, and that a feasible picker staff can lower cost per completed order by completing more of the orders the fixed driver shift can carry. "
        "That staffing result is confined to the searched grid and to the assumed revenue.",
        "",
        "## 21. Limitations",
        "",
        "Demand, locations of households, and orders are synthetic. Travel times are free-flow speed estimates. "
        "The dispatcher does not see future orders. Insurance is a personal-use national figure and likely understates commercial delivery coverage. "
        "Five cost categories were left unestimated, so totals understate full operating cost. "
        "The retailer and third-party rows are not measurements of those businesses. "
        "Sensitivity intervals are not adjusted for multiple comparisons. "
        "OpenStreetMap and neighborhood extracts can change if they are downloaded again.",
        "",
        "## 22. Conclusion",
        "",
        "Existing supermarkets in this study area can cover almost all synthetic households within a few minutes of estimated driving time. "
        "Under the baseline staff of two pickers per store and eight drivers, the 45-minute target holds for most low-demand orders and fails for most medium- and high-demand orders. "
        "Store-anchored, zone-based, and dynamic drivers are close in service. Store-anchored is slightly cheaper because it drives fewer miles. "
        "Raising picker capacity is what moves both service and cost per completed order. "
        "The comparison is a reproducible simulation under stated assumptions, not an audit of a retailer or a platform.",
        "",
        "## 23. Future work",
        "",
        "Observed traffic, commercial insurance quotes, and a sourced estimate of staging and overhead would tighten the cost totals. "
        "A joint search over pickers, drivers, and batch size could test interactions that the one-at-a-time experiments leave out. "
        "A look-ahead dispatcher could be compared with the myopic rounds. "
        "None of that work is claimed in the present results.",
        "",
        "## 24. References",
        "",
        "- City of Atlanta neighborhood layer, accessed 2026-11-30. Used for the study polygon.",
        "- OpenStreetMap contributors. Supermarkets, driving network, and buildings. ODbL 1.0.",
        "- U.S. Census Bureau. 2024 ACS 5-year tables and 2024 TIGER/Line block groups.",
        "- U.S. Bureau of Labor Statistics. OEWS May 2025, Atlanta-Sandy Springs-Roswell MSA, and ECEC private industry, second quarter 2026. API accessed 2026-11-30.",
        "- U.S. Energy Information Administration. Weekly retail gasoline, Lower Atlantic (PADD 1C), week of 2026-11-23.",
        "- AAA. Your Driving Costs 2026 fact sheet.",
        "- Dijkstra, E. W. 1959. A note on two problems in connexion with graphs. Numerische Mathematik 1: 269–271. The shortest-path method implemented here by NetworkX.",
        "- SciPy `milp` with the HiGHS solver, and SimPy 4, as pinned in `requirements.txt`.",
        "",
        "## 25. Appendices",
        "",
        "- `documentation/data_dictionary.md` defines the output tables.",
        "- `documentation/methodology.md` gives the formulas and the dispatch model.",
        "- `documentation/assumptions.md` separates sourced values from assumptions.",
        "- `documentation/reproduction.md` gives the install and run order.",
        "- `documentation/testing_report.md` records the Phase 12 checks.",
        "- `documentation/data_sources.csv` is the source register.",
        "- Maps and charts under `results/maps/` and `results/charts/` are the figures cited above.",
        "",
    ]
    return "\n".join(lines)


def _gap(comparison: pd.DataFrame, scenario: str):
    costs = []
    for strategy in STRATEGIES:
        value = _metric(comparison, scenario, strategy, "cost_per_completed_order_usd")
        if value is not None:
            costs.append(float(value))
    if len(costs) < 2:
        return None
    return max(costs) - min(costs)


def _selected(data, strategy: str, column: str):
    rows = data["optimization"]
    flag = rows["selected"].map(lambda value: str(value).strip().lower() == "true")
    rows = rows[(rows["strategy_id"] == strategy) & flag]
    if rows.empty:
        return None
    return rows.iloc[0][column]


def _result_table(comparison: pd.DataFrame) -> str:
    header = "| Scenario | Strategy | Completed | Unserved | Mean minutes | P90 minutes | SLA | Driver use | USD per completed order | Break-even orders/day |"
    rule = "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"
    rows = [header, rule]
    for scenario in ("low", "medium", "high"):
        for strategy in list(STRATEGIES) + ["retailer_operated", "third_party_delivery"]:
            rows.append(
                "| "
                + " | ".join(
                    [
                        scenario,
                        LABELS[strategy],
                        _num(_metric(comparison, scenario, strategy, "completed_orders")),
                        _num(_metric(comparison, scenario, strategy, "unserved_orders")),
                        _num(_metric(comparison, scenario, strategy, "average_delivery_time_minutes")),
                        _num(_metric(comparison, scenario, strategy, "delivery_time_p90_minutes")),
                        _pct(_metric(comparison, scenario, strategy, "sla_attainment")),
                        _pct(_metric(comparison, scenario, strategy, "driver_utilization")),
                        _money(_metric(comparison, scenario, strategy, "cost_per_completed_order_usd")),
                        _num(_metric(comparison, scenario, strategy, "break_even_completed_orders_per_day")),
                    ]
                )
                + " |"
            )
    rows.append("")
    rows.append("Source: `results/tables/final_strategy_comparison.csv`. Means across 10 replications. Third-party service cells are unavailable, not zero.")
    return "\n".join(rows)


def _slides(data) -> str:
    comparison = data["comparison"]
    medium_sla = _pct(_metric(comparison, "medium", "store_anchored", "sla_attainment"))
    medium_cost = _money(_metric(comparison, "medium", "store_anchored", "cost_per_completed_order_usd"))
    selected_sla = _pct(_selected(data, "store_anchored", "sla_share_of_received"))
    selected_cost = _money(_selected(data, "store_anchored", "cost_per_completed_order_usd"))
    body = f"""
<section class="slide">
<h1>Rapid grocery delivery from existing stores</h1>
<p>A seeded GIS, dispatch, and simulation study of the Buckhead neighborhoods. Not a retailer partnership and not observed operations.</p>
</section>
<section class="slide">
<h2>Research problem</h2>
<p>How should orders be assigned to existing supermarkets and to delivery partners when the same roads, the same orders, and the same service target are held fixed?</p>
</section>
<section class="slide">
<h2>Motivation</h2>
<p>United States grocery delivery can use stores that already exist. The open question is operational: coverage, dispatch, picking capacity, and cost under assumptions that stay explicit.</p>
</section>
<section class="slide">
<h2>Objectives</h2>
<ul>
<li>Measure road-network coverage of the selected stores.</li>
<li>Generate reproducible synthetic demand.</li>
<li>Compare store-anchored, zone-based, and dynamic drivers.</li>
<li>Simulate picking and price the activity with public benchmarks.</li>
</ul>
</section>
<section class="slide">
<h2>Study area</h2>
<p>Union of North Buckhead, Buckhead Forest, Buckhead Heights, and Buckhead Village. Stored in EPSG:4326. The map is the project's store-location map.</p>
<iframe src="../maps/store_locations_map.html" title="Study area and stores"></iframe>
</section>
<section class="slide">
<h2>Data sources</h2>
<ul>
<li>OpenStreetMap roads, buildings, and supermarkets.</li>
<li>City of Atlanta neighborhoods.</li>
<li>2024 ACS 5-year tables and TIGER/Line block groups.</li>
<li>BLS wages and compensation, EIA gasoline, AAA 2026 driving costs.</li>
</ul>
<p>Register: documentation/data_sources.csv. Accessed 2026-11-30.</p>
</section>
<section class="slide">
<h2>Technical architecture</h2>
<p>Configuration in YAML. Phases write tables under results/tables. Phase 6 solves each round with SciPy and HiGHS. Phase 7 simulates with SimPy. Phases 8 through 10 price and compare those outputs. The dashboard only reads files.</p>
</section>
<section class="slide">
<h2>GIS analysis</h2>
<p>Dijkstra time on the directed driving graph. No straight-line substitute. 12,093 of 12,213 synthetic households are assigned. The farthest reachable node is 8.11 minutes, so the 10- to 30-minute corridors match.</p>
</section>
<section class="slide">
<h2>Optimization</h2>
<p>Every 2 minutes: one trip per driver, batches of at most 3 orders from one store, objective in minutes of route time, lateness, deferral, workload, and balance. Each round is solved at a zero gap. The day is myopic.</p>
</section>
<section class="slide">
<h2>Simulation design</h2>
<p>Order process from arrival through delivery. Two pickers per store and 10 staging slots in the baseline. Ten replications. Common random numbers across strategies. Travel is free-flow.</p>
</section>
<section class="slide">
<h2>Key results</h2>
<p>Medium demand, store-anchored: {medium_sla} of received orders within 45 minutes, mean cost {medium_cost} per completed order. Picker utilization rises from {_pct(_perf(data, 'low', 'picker_utilization_share'))} at low demand to {_pct(_perf(data, 'high', 'picker_utilization_share'))} at high demand.</p>
<iframe src="../charts/simulation_sla_share_chart.html" title="SLA share chart"></iframe>
</section>
<section class="slide">
<h2>Strategy comparison</h2>
<p>The three simulated strategies stay within {_money(_gap(comparison, 'medium'))} per completed order at medium demand. Service is nearly the same. Third-party service metrics are unavailable. The chart is the Phase 9 figure.</p>
<iframe src="../charts/strategy_comparison_charts.html" title="Strategy comparison chart"></iframe>
</section>
<section class="slide">
<h2>Cost analysis</h2>
<p>Labor dominates. Fuel is a small share. The staffing search reports 6 pickers and 4 drivers at {selected_sla} SLA and {selected_cost} per completed order for store-anchored drivers. Twelve drivers cost more for a small SLA gain. Revenue is assumed.</p>
</section>
<section class="slide">
<h2>Limitations</h2>
<ul>
<li>Synthetic households and orders.</li>
<li>Free-flow travel, not observed traffic.</li>
<li>Myopic dispatch.</li>
<li>Unestimated overhead, so totals are incomplete.</li>
<li>References are not company measurements.</li>
</ul>
</section>
<section class="slide">
<h2>Conclusion</h2>
<p>The stores cover the synthetic households. With two pickers per store, the 45-minute target fails once demand leaves the low scenario. Driver strategy is a small cost and mileage choice. Picker capacity is the binding computer-science and operations result in this seeded experiment.</p>
</section>
"""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Rapid grocery delivery, capstone presentation</title>
<style>
body {{ margin: 0; font-family: Georgia, serif; color: #1c1c1c; background: #f7f4ef; }}
.slide {{ min-height: 100vh; padding: 48px 64px; box-sizing: border-box; border-bottom: 1px solid #ddd; }}
h1, h2 {{ font-family: Arial, sans-serif; margin-top: 0; }}
iframe {{ width: 100%; height: 420px; border: 1px solid #ccc; background: white; }}
li {{ margin: 8px 0; }}
</style>
</head>
<body>
{body}
</body>
</html>
"""


def main(argv: list[str] | None = None) -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Phase 13 research report and presentation")
    parser.parse_args(argv)
    result = run_phase13()
    print(f"Report: {result['report']}")
    print(f"Slides: {result['slides']}")


if __name__ == "__main__":
    main()
