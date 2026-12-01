"""Academic dashboard for the saved research outputs.

Run from the repository root:

    .venv/bin/python -m streamlit run dashboard/app.py

The pages read tables and maps that earlier phases already wrote. They do not
generate demand, dispatch orders, or recalculate costs.
"""

from pathlib import Path

import pandas as pd
import streamlit as st

from reader import (
    ALL_STRATEGIES,
    SCENARIOS,
    SECTIONS,
    SIMULATED_STRATEGIES,
    config_note,
    evidence_summary,
    file_status,
    project_root,
    read_table,
    select_rows,
)

ROOT = project_root(Path(__file__))
MAP_HEIGHT = 560


def main() -> None:
    st.set_page_config(page_title="Grocery delivery research", layout="wide")
    st.title("Geospatial cost optimization for rapid grocery delivery")
    st.caption(
        "Research dashboard for the Buckhead study area. Figures are labeled synthetic, "
        "derived, assumed, sourced, or simulated. None of them are observed retailer operations."
    )
    section = st.sidebar.radio("Section", SECTIONS)
    scenario = st.sidebar.selectbox("Demand scenario", SCENARIOS, index=1)
    strategy = st.sidebar.selectbox("Strategy", ALL_STRATEGIES, index=0)
    st.sidebar.markdown("**Assumptions**")
    for filename in ("demand.yaml", "simulation.yaml", "costs.yaml", "experiments.yaml"):
        note = config_note(ROOT, filename)
        if note:
            st.sidebar.caption(f"{filename}: {note}")
    pages = {
        "Study area": study_area,
        "Demand": demand,
        "Coverage": coverage,
        "Simulation": simulation,
        "Financial": financial,
        "Strategy comparison": strategy_comparison,
    }
    pages[section](scenario, strategy)


def study_area(_scenario: str, _strategy: str) -> None:
    st.header("Study area")
    st.write(
        "The study polygon is the union of four official City of Atlanta neighborhoods. "
        "Store coordinates come from OpenStreetMap and were checked against retailer pages. "
        "Roads, buildings, and census tables are public sources. Travel time is a speed estimate, not observed traffic."
    )
    stores = read_table(ROOT, "data/processed/stores/stores.csv")
    show_table("Selected and reviewed stores", stores, "Store coordinates are derived from OpenStreetMap.")
    show_map("results/maps/store_locations_map.html", "Store locations")
    show_map("results/maps/road_network_map.html", "Driving network")
    buildings = read_table(ROOT, "data/processed/buildings/building_classification_summary.csv")
    show_table("Residential building classification", buildings, "Building footprints are an OpenStreetMap extract.")
    demographics = read_table(ROOT, "data/processed/boundaries/acs_demographics.csv")
    if demographics is None:
        missing("data/processed/boundaries/acs_demographics.csv")
    else:
        columns = [
            column for column in (
                "block_group_geoid",
                "B01003_E001_parsed",
                "B11001_E001_parsed",
                "B19013_E001_parsed",
                "B19013_E001_status",
                "data_class",
            )
            if column in demographics.columns
        ]
        st.subheader("Census block groups that meet the study polygon")
        st.caption("Population is B01003, households are B11001, and median income is B19013. Units are people, households, and USD. Sourced from the 2024 ACS 5-year tables.")
        st.dataframe(demographics[columns], hide_index=True, width="stretch")
        st.caption(evidence_summary(demographics))
    show_map("results/maps/demographic_maps.html", "Demographic maps")


def demand(scenario: str, _strategy: str) -> None:
    st.header("Demand analysis")
    st.write(
        f"Households and orders are synthetic. The selector is {scenario}. "
        "Order counts are a Poisson draw around an assumed mean, not observed tickets."
    )
    summary = read_table(ROOT, "results/tables/demand_summary.csv")
    if summary is None:
        missing("results/tables/demand_summary.csv")
    else:
        rows = summary[summary["scenario"].isin([scenario, "all"])]
        show_table(f"Demand summary, {scenario}", rows, "Values are synthetic or estimated from ACS household counts.")
    show_html_chart("results/charts/hourly_demand_chart.html", "Hourly order arrivals")
    show_map("results/maps/demand_distribution_map.html", "Household and order locations")


def coverage(scenario: str, _strategy: str) -> None:
    st.header("Geographic coverage")
    st.write(
        "Coverage uses estimated driving time on the OpenStreetMap network. "
        "A household can be inside the travel-time threshold and still be unassigned when it cannot snap to the network."
    )
    threshold = st.selectbox("Travel-time threshold (minutes)", (10, 15, 20, 30), index=2)
    table = read_table(ROOT, "results/tables/coverage_summary.csv")
    if table is None:
        missing("results/tables/coverage_summary.csv")
    else:
        thresholds = table[table["record_type"] == "threshold_coverage"]
        chosen = thresholds[pd.to_numeric(thresholds["threshold_minutes"], errors="coerce") == threshold]
        show_table(f"Household coverage at {threshold} minutes", chosen, "Household counts are derived from the travel-time matrix. Population is an area-weighted ACS estimate.")
        reasons = table[table["record_type"] == "unserved_reason"]
        show_table("Why households were left unassigned", reasons, "Counts at the assignment threshold.")
    unserved = read_table(ROOT, "data/processed/households/unserved_households.csv")
    if unserved is None:
        missing("data/processed/households/unserved_households.csv")
    else:
        st.subheader("Unserved households")
        st.caption(f"{len(unserved):,} unassigned household points. Evidence: synthetic locations, derived assignment.")
        if "reason" in unserved.columns:
            st.dataframe(unserved["reason"].value_counts().rename("households"), width="stretch")
        st.dataframe(unserved.head(50), hide_index=True, width="stretch")
    show_html_chart("results/charts/coverage_comparison.html", "Coverage comparison")
    show_map("results/maps/service_area_map.html", "Service areas and assignments")


def simulation(scenario: str, strategy: str) -> None:
    st.header("Operational simulation")
    chosen = strategy if strategy in SIMULATED_STRATEGIES else "store_anchored"
    if strategy not in SIMULATED_STRATEGIES:
        st.info(f"{strategy} is a reference, not a separate simulation. Showing {chosen}.")
    st.write(
        f"{scenario}, {chosen}. Means are across replications. "
        "Driver availability is paid time with no trip. Delivery time is minutes from order arrival to drop-off. "
        "These are simulated results, not observed operations."
    )
    summary = select_rows(read_table(ROOT, "results/tables/simulation_summary.csv"), scenario, chosen)
    if summary is None:
        missing("results/tables/simulation_summary.csv")
    else:
        metrics = [
            "orders_received",
            "orders_completed",
            "orders_unserved",
            "sla_share_of_received",
            "mean_fulfillment_minutes",
            "p90_fulfillment_minutes",
            "driver_utilization_share",
            "driver_idle_minutes",
            "picker_utilization_share",
        ]
        present = [metric for metric in metrics if metric in summary.columns]
        means = summary[present].apply(pd.to_numeric, errors="coerce").mean()
        st.subheader("Replication means")
        st.dataframe(means.rename("mean").to_frame(), width="stretch")
        st.caption(evidence_summary(summary) or "Evidence: simulated, not observed.")
    drivers = select_rows(read_table(ROOT, "results/tables/driver_utilization.csv"), scenario, chosen)
    if drivers is not None:
        state_columns = [
            column for column in (
                "to_store_minutes",
                "waiting_at_store_minutes",
                "delivering_minutes",
                "returning_minutes",
                "repositioning_minutes",
                "idle_minutes",
                "utilization_share",
            )
            if column in drivers.columns
        ]
        st.subheader("Driver time by state")
        st.caption("Minutes per driver-replication, then averaged. Idle minutes are available time with no trip.")
        st.dataframe(drivers[state_columns].apply(pd.to_numeric, errors="coerce").mean().rename("mean minutes or share"), width="stretch")
    workload = select_rows(read_table(ROOT, "results/tables/store_workload.csv"), scenario, chosen)
    show_table("Store workload", workload, "Picker utilization is busy minutes divided by staffed picker hours.")
    for relative, title in (
        ("results/charts/simulation_sla_share_chart.html", "SLA share"),
        ("results/charts/simulation_driver_utilization_chart.html", "Driver utilization"),
        ("results/charts/simulation_picker_utilization_chart.html", "Picker utilization"),
        (f"results/charts/simulation_time_breakdown_{scenario}_chart.html", "Where order time goes"),
    ):
        show_html_chart(relative, title)


def financial(scenario: str, strategy: str) -> None:
    st.header("Financial analysis")
    st.write(
        f"{scenario}, {strategy}. Costs are estimates from simulated activity and public benchmarks. "
        "Revenue is assumed. Amounts are USD. A blank component was not estimated and is excluded from the total."
    )
    breakdown = select_rows(read_table(ROOT, "results/tables/cost_breakdown.csv"), scenario, strategy)
    show_table("Cost breakdown", breakdown, "Daily means across replications. Cost per mile uses simulated road miles.")
    comparison = select_rows(read_table(ROOT, "results/tables/strategy_cost_comparison.csv"), scenario, strategy)
    if comparison is None:
        missing("results/tables/strategy_cost_comparison.csv")
    else:
        wanted = comparison[comparison["metric"].isin([
            "cost_per_completed_order_usd",
            "cost_per_received_order_usd",
            "operating_cost_per_mile_usd",
            "total_operating_cost_usd",
        ])]
        show_table("Cost per order and per mile", wanted, "USD. The paired difference compares the strategy with store-anchored.")
    break_even = select_rows(read_table(ROOT, "results/tables/break_even_analysis.csv"), scenario, strategy)
    if break_even is not None and "base_case" in break_even.columns:
        base = break_even[break_even["base_case"].map(lambda value: str(value).lower() == "true")]
        show_table("Base-case break-even", base, "Completed orders per day. Revenue is assumed.")
        with st.expander("Fee and margin grid"):
            st.dataframe(break_even, hide_index=True, width="stretch")
    else:
        missing("results/tables/break_even_analysis.csv")
    sensitivity = select_rows(read_table(ROOT, "results/tables/sensitivity_results.csv"), strategy=strategy)
    if sensitivity is None:
        missing("results/tables/sensitivity_results.csv")
    else:
        factor = st.selectbox("Sensitivity factor", sorted(sensitivity["factor"].dropna().unique()))
        metric = st.selectbox(
            "Sensitivity metric",
            ["sla_share_of_received", "cost_per_completed_order_usd", "orders_completed", "break_even_completed_orders_per_day"],
        )
        rows = sensitivity[(sensitivity["factor"] == factor) & (sensitivity["metric"] == metric)]
        show_table(f"{factor}, {metric}", rows, "Difference from the baseline level. Intervals are not adjusted for the number of factors.")
    show_html_chart("results/charts/sensitivity_charts.html", "Sensitivity charts")
    show_html_chart("results/reports/financial_summary.html", "Financial summary")


def strategy_comparison(scenario: str, _strategy: str) -> None:
    st.header("Strategy comparison")
    st.write(
        f"{scenario}. Store-anchored, zone-based, and dynamic repositioning are simulated on the same orders. "
        "Retailer-operated and third-party rows are references. Unavailable means the value was not measured."
    )
    table = select_rows(read_table(ROOT, "results/tables/final_strategy_comparison.csv"), scenario)
    show_table("Comparison", table, "Average delivery time is minutes from order arrival to drop-off. Coverage is the share of synthetic households assigned to a store.")
    show_html_chart("results/charts/strategy_comparison_charts.html", "Comparison charts")
    report = ROOT / "results/reports/strategy_comparison_report.md"
    if report.is_file():
        with st.expander("Written comparison"):
            st.markdown(report.read_text(encoding="utf-8"))
    else:
        missing("results/reports/strategy_comparison_report.md")


def show_table(title: str, frame: pd.DataFrame | None, caption: str) -> None:
    st.subheader(title)
    if frame is None:
        st.warning(f"{title} is not available. Run the phase that writes it.")
        return
    if frame.empty:
        st.info("The saved file has no rows for this filter.")
        return
    st.dataframe(frame, hide_index=True, width="stretch")
    note = evidence_summary(frame)
    st.caption(caption if not note else f"{caption} {note}")


def show_map(relative: str, title: str) -> None:
    st.subheader(title)
    path = ROOT / relative
    status = file_status(ROOT, relative)
    if status == "missing":
        missing(relative)
        return
    if status != "present":
        st.caption(f"{relative} is {status}.")
        if not st.checkbox(f"Load {title}", value=False, key=f"load-{relative}"):
            return
    st.iframe(path, height=MAP_HEIGHT)


def show_html_chart(relative: str, title: str) -> None:
    path = ROOT / relative
    st.subheader(title)
    if not path.is_file():
        missing(relative)
        return
    if path.stat().st_size > 1_500_000:
        missing(relative)
        return
    st.iframe(path, height=640)


def missing(relative: str) -> None:
    st.warning(f"Missing output: {relative}")


if __name__ == "__main__":
    main()
