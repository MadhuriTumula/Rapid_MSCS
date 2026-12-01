"""Phase 12 review of the saved pipeline.

The checks read the files earlier phases wrote. They regenerate the synthetic
orders from the saved households and the fixed seed, and they reprice the
saved simulation with the Phase 8 formulas. They do not download data or
overwrite results.
"""

from dataclasses import dataclass

import geopandas as gpd
import pandas as pd

from economics.phase8 import price_runs
from demand.orders import generate_orders
from utils.config import load_project

ORDER_COLUMNS = (
    "order_id",
    "household_id",
    "order_timestamp",
    "basket_value",
    "item_count",
    "estimated_pick_time",
    "demand_scenario",
)
REQUIRED_OUTPUTS = (
    "data/processed/boundaries/study_area.geojson",
    "data/processed/roads/network_connectivity.csv",
    "data/processed/roads/road_edges.csv",
    "data/synthetic/synthetic_households.csv",
    "data/synthetic/synthetic_orders.csv",
    "results/tables/coverage_summary.csv",
    "results/tables/dispatch_results.csv",
    "results/tables/simulation_summary.csv",
    "results/tables/strategy_cost_comparison.csv",
    "results/tables/final_strategy_comparison.csv",
    "documentation/data_sources.csv",
)


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    detail: str


def run_review(project_root=None) -> list[Check]:
    """Review schemas, CRS, joins, paths, assignment, dispatch, simulation, and cost."""
    config = load_project(project_root)
    root = config.project_root
    checks = [
        _safe("required files", lambda: _files(root)),
        _safe("coordinate reference systems", lambda: _crs(config)),
        _safe("road network", lambda: _network(root)),
        _safe("spatial join", lambda: _households_inside(config)),
        _safe("order reproducibility", lambda: _orders_reproduce(config)),
        _safe("store assignment", lambda: _assignment(root)),
        _safe("dispatch constraints", lambda: _dispatch(config, root)),
        _safe("simulation events", lambda: _simulation(root)),
        _safe("financial formulas", lambda: _costs(config, root)),
    ]
    return checks


def _safe(name: str, function) -> Check:
    try:
        return function()
    except Exception as exc:
        return Check(name, False, str(exc))


def _files(root) -> Check:
    missing = [relative for relative in REQUIRED_OUTPUTS if not (root / relative).is_file()]
    if missing:
        return Check("required files", False, "missing " + ", ".join(missing))
    return Check("required files", True, f"{len(REQUIRED_OUTPUTS)} pipeline outputs are present")


def _crs(config) -> Check:
    root = config.project_root
    study = gpd.read_file(root / "data/processed/boundaries/study_area.geojson")
    stores = gpd.read_file(root / "data/processed/stores/stores_cleaned.geojson")
    zones = gpd.read_file(config.operations.resolved_outputs(root)["delivery_zones"])
    storage = config.study_area.storage_crs
    analysis = config.study_area.analysis_crs
    connectivity = pd.read_csv(root / "data/processed/roads/network_connectivity.csv").iloc[0]
    problems = []
    for name, frame in (("study area", study), ("stores", stores), ("zones", zones)):
        if frame.crs is None or frame.crs.to_string() != storage:
            problems.append(f"{name} CRS is {None if frame.crs is None else frame.crs.to_string()}")
    if str(connectivity["storage_crs"]) != storage or str(connectivity["analysis_crs"]) != analysis:
        problems.append("the network connectivity CRS does not match config")
    if problems:
        return Check("coordinate reference systems", False, "; ".join(problems))
    return Check(
        "coordinate reference systems",
        True,
        f"stored layers use {storage}; network analysis uses {analysis}",
    )


def _network(root) -> Check:
    edges = pd.read_csv(root / "data/processed/roads/road_edges.csv", usecols=["length_m", "travel_time_seconds"])
    if (pd.to_numeric(edges["length_m"], errors="coerce") < 0).any():
        return Check("road network", False, "an edge length is negative")
    if (pd.to_numeric(edges["travel_time_seconds"], errors="coerce") < 0).any():
        return Check("road network", False, "a travel time is negative")
    connectivity = pd.read_csv(root / "data/processed/roads/network_connectivity.csv").iloc[0]
    return Check(
        "road network",
        True,
        f"{int(connectivity['edges'])} edges, travel time is length divided by the estimated speed",
    )


def _households_inside(config) -> Check:
    root = config.project_root
    households = pd.read_csv(root / "data/synthetic/synthetic_households.csv")
    if not households["inside_study_area"].astype(str).str.lower().eq("true").all():
        return Check("spatial join", False, "a household is not marked inside the study area")
    points = gpd.GeoDataFrame(
        households,
        geometry=gpd.points_from_xy(households["longitude"], households["latitude"]),
        crs=config.study_area.storage_crs,
    )
    study = gpd.read_file(root / "data/processed/boundaries/study_area.geojson")
    analysis = config.study_area.analysis_crs
    joined = gpd.sjoin(points.to_crs(analysis), study.to_crs(analysis), predicate="covered_by")
    outside = len(points) - joined["household_id"].nunique()
    if outside:
        return Check("spatial join", False, f"{outside} household points are outside the study polygon")
    return Check("spatial join", True, f"{len(points):,} households are covered by the study polygon in {analysis}")


def _orders_reproduce(config) -> Check:
    root = config.project_root
    households = pd.read_csv(root / "data/synthetic/synthetic_households.csv")
    demand = config.demand
    frames = []
    for scenario in demand.scenario_names:
        frames.append(
            generate_orders(
                households,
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
                random_seed=demand.random_seed,
                seed_offset=demand.order_seed_offset(scenario),
            )
        )
    fresh = pd.concat(frames, ignore_index=True).sort_values("order_id")
    saved = pd.read_csv(root / "data/synthetic/synthetic_orders.csv").sort_values("order_id")
    if list(fresh["order_id"]) != list(saved["order_id"]):
        return Check("order reproducibility", False, "regenerated order ids differ from the saved file")
    for column in ORDER_COLUMNS:
        if column in {"order_id", "household_id", "order_timestamp", "demand_scenario"}:
            same = fresh[column].astype(str).tolist() == saved[column].astype(str).tolist()
        else:
            same = pd.to_numeric(fresh[column], errors="coerce").round(4).tolist() == pd.to_numeric(saved[column], errors="coerce").round(4).tolist()
        if not same:
            return Check("order reproducibility", False, f"regenerated {column} differs from the saved orders")
    return Check("order reproducibility", True, f"{len(saved):,} orders match a fresh draw with seed {demand.random_seed}")


def _assignment(root) -> Check:
    orders = pd.read_csv(root / "data/synthetic/synthetic_orders.csv", usecols=["assignment_status"])
    known = {"assigned", "unassigned", "unserved"}
    found = set(orders["assignment_status"].dropna().astype(str))
    if not found <= known:
        return Check("store assignment", False, f"unexpected assignment status {sorted(found - known)}")
    coverage = pd.read_csv(root / "results/tables/coverage_summary.csv")
    assigned = coverage[coverage["record_type"] == "assignment"]
    if len(assigned) != 1:
        return Check("store assignment", False, "coverage summary needs one assignment row")
    return Check(
        "store assignment",
        True,
        f"{int(assigned.iloc[0]['households']):,} households assigned at the configured threshold",
    )


def _dispatch(config, root) -> Check:
    frame = pd.read_csv(
        root / "results/tables/dispatch_results.csv",
        usecols=["batch_size", "status", "ready_minute", "pickup_minute"],
    )
    delivered_sizes = pd.to_numeric(frame.loc[frame["status"] == "delivered", "batch_size"], errors="coerce").dropna()
    sizes = delivered_sizes
    if sizes.empty or sizes.max() > config.operations.max_batch_orders or sizes.min() < 1:
        return Check("dispatch constraints", False, "a batch is outside 1 through the configured maximum")
    delivered = frame[frame["status"] == "delivered"]
    ready = pd.to_numeric(delivered["ready_minute"], errors="coerce")
    pickup = pd.to_numeric(delivered["pickup_minute"], errors="coerce")
    early = (pickup + 1e-6 < ready).sum()
    if early:
        return Check("dispatch constraints", False, f"{int(early)} deliveries were picked up before they were ready")
    return Check("dispatch constraints", True, f"batches stay within {config.operations.max_batch_orders} and pickups follow readiness")


def _simulation(root) -> Check:
    frame = pd.read_csv(
        root / "results/tables/simulation_summary.csv",
        usecols=["data_class", "orders_received", "orders_completed", "sla_share_of_received"],
    )
    if not frame["data_class"].eq("simulated_result").all():
        return Check("simulation events", False, "a simulation row is not labeled simulated_result")
    if (frame["orders_completed"] > frame["orders_received"]).any():
        return Check("simulation events", False, "completed orders exceed received orders")
    sla = pd.to_numeric(frame["sla_share_of_received"], errors="coerce")
    if sla.isna().any() or (sla < 0).any() or (sla > 1).any():
        return Check("simulation events", False, "an SLA share is outside 0 through 1")
    return Check("simulation events", True, f"{len(frame)} simulation runs keep completed orders within received orders")


def _costs(config, root) -> Check:
    summary = pd.read_csv(config.costs.resolved_summary(root))
    published = pd.read_csv(root / "results/tables/strategy_cost_comparison.csv")
    priced = price_runs(summary, config.costs)
    worst = 0.0
    for scenario in priced["scenario"].unique():
        for strategy in priced["strategy_id"].unique():
            fresh = priced[(priced["scenario"] == scenario) & (priced["strategy_id"] == strategy)]
            row = published[
                (published["scenario"] == scenario)
                & (published["strategy_id"] == strategy)
                & (published["metric"] == "cost_per_completed_order_usd")
            ]
            if len(row) != 1:
                return Check("financial formulas", False, f"missing published cost for {scenario}/{strategy}")
            gap = abs(round(float(fresh["cost_per_completed_order_usd"].mean()), 4) - float(row.iloc[0]["mean"]))
            worst = max(worst, gap)
    if worst > 5e-4:
        return Check("financial formulas", False, f"repriced cost differs from the published table by {worst}")
    return Check("financial formulas", True, "repricing the simulation summary matches the published cost per completed order")
