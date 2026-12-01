"""Phase 8 cost model: traceability, arithmetic, recalculation, and break-even."""

import dataclasses
import shutil
from pathlib import Path

import networkx as nx
import pandas as pd
import pytest
import yaml

from economics.cost_model import FORMULAS, SIMULATION_COLUMNS, break_even_orders, revenue_per_completed_order, run_cost
from economics.phase8 import (
    break_even_analysis,
    cost_breakdown,
    price_runs,
    read_simulation_summary,
    run_phase8,
    strategy_cost_comparison,
)
from optimization.node_times import METERS_PER_MILE, NodeTimes
from utils.config import STRATEGY_IDS, load_project
from utils.cost_config import COST_COMPONENTS, FORMULA_COMPONENTS, PARAMETER_RANGES
from utils.exceptions import ConfigurationError, ProjectError

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def costs():
    return load_project(PROJECT_ROOT).costs


def _row(**overrides) -> dict:
    row = {
        "run_id": "medium-store_anchored-r01",
        "scenario": "medium",
        "strategy_id": "store_anchored",
        "replication": 1,
        "orders_received": 100,
        "orders_completed": 80,
        "picker_capacity_minutes": 600.0,
        "picker_minutes_after_close": 30.0,
        "packing_minutes": 120.0,
        "driver_scheduled_minutes": 480.0,
        "driver_busy_minutes": 300.0,
        "driver_idle_minutes": 200.0,
        "driver_overtime_minutes": 20.0,
        "driver_miles": 120.0,
        "vehicles_used": 2,
        "basket_value_delivered_usd": 4000.0,
        "data_class": "simulated_result",
    }
    row.update(overrides)
    return row


def _with_parameter(costs, name, value):
    parameters = dict(costs.parameters)
    parameters[name] = dataclasses.replace(parameters[name], value=value)
    return dataclasses.replace(costs, parameters=parameters)


def _with_component(costs, name, method, amount=None):
    components = tuple(
        dataclasses.replace(item, method=method, daily_amount_usd=amount) if item.name == name else item
        for item in costs.components
    )
    return dataclasses.replace(costs, components=components)


def _rewrite(root: Path, mutate) -> None:
    path = root / "config" / "costs.yaml"
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    mutate(loaded)
    path.write_text(yaml.safe_dump(loaded, sort_keys=False), encoding="utf-8")


def _summary(scenarios=("medium",), replications=2) -> pd.DataFrame:
    rows = []
    for scenario in scenarios:
        for replication in range(1, replications + 1):
            for offset, strategy in enumerate(STRATEGY_IDS):
                rows.append(
                    _row(
                        run_id=f"{scenario}-{strategy}-r{replication:02d}",
                        scenario=scenario,
                        strategy_id=strategy,
                        replication=replication,
                        driver_miles=120.0 + 40.0 * offset + replication,
                        orders_completed=80 + replication,
                    )
                )
    return pd.DataFrame(rows)


def test_every_component_and_parameter_is_configured(costs) -> None:
    assert set(FORMULAS) == FORMULA_COMPONENTS
    assert [item.name for item in costs.components] == list(COST_COMPONENTS)
    assert set(costs.parameters) == set(PARAMETER_RANGES)
    for formula in FORMULAS.values():
        assert set(formula.parameters) <= set(costs.parameters)
        assert set(formula.inputs) <= set(SIMULATION_COLUMNS)
        for name in formula.parameters:
            assert name in formula.text


def test_sourced_parameters_trace_to_retrieved_sources(costs) -> None:
    sources = load_project(PROJECT_ROOT).data_sources
    for parameter in costs.parameters.values():
        if parameter.basis == "assumed":
            assert parameter.source_id is None
            assert parameter.note
            continue
        record = sources.dataset(parameter.source_id)
        assert record.status == "retrieved"
        assert record.date_accessed is not None
        assert parameter.reference_period and parameter.geography and parameter.source_detail
    for name in ("driver_hourly_wage_usd", "picker_hourly_wage_usd", "gasoline_usd_per_gallon"):
        assert costs.parameters[name].basis == "sourced"
    assert costs.parameters["driver_hourly_wage_usd"].geography.startswith("Atlanta")


def test_sourced_parameter_must_name_a_retrieved_dataset(project_copy: Path) -> None:
    _rewrite(project_copy, lambda loaded: loaded["parameters"]["gasoline_usd_per_gallon"].update(source_id="openstreetmap"))
    with pytest.raises(ConfigurationError, match="retrieved dataset"):
        load_project(project_copy)


def test_assumed_parameter_cannot_claim_a_source(project_copy: Path) -> None:
    _rewrite(project_copy, lambda loaded: loaded["parameters"]["operating_days_per_month"].update(source_id="bls_ecec"))
    with pytest.raises(ConfigurationError, match="assumed, so source_id must be null"):
        load_project(project_copy)


def test_revenue_cannot_be_presented_as_sourced(project_copy: Path) -> None:
    def mark(loaded: dict) -> None:
        loaded["parameters"]["delivery_fee_usd_per_order"].update(
            basis="sourced", source_id="bls_ecec", source_detail="x", reference_period="x", geography="x"
        )

    _rewrite(project_copy, mark)
    with pytest.raises(ConfigurationError, match="revenue assumption"):
        load_project(project_copy)


def test_missing_parameter_value_is_rejected(project_copy: Path) -> None:
    _rewrite(project_copy, lambda loaded: loaded["parameters"]["maintenance_usd_per_mile"].update(value=None))
    with pytest.raises(ConfigurationError, match="no default"):
        load_project(project_copy)


def test_component_without_formula_needs_an_amount(project_copy: Path) -> None:
    _rewrite(project_copy, lambda loaded: loaded["components"]["customer_support"].update(method="formula"))
    with pytest.raises(ConfigurationError, match="has no formula"):
        load_project(project_copy)
    _rewrite(project_copy, lambda loaded: loaded["components"]["customer_support"].update(method="daily_amount"))
    with pytest.raises(ConfigurationError, match="daily_amount_usd is required"):
        load_project(project_copy)


def test_sensitivity_grid_must_contain_the_base_case(project_copy: Path) -> None:
    _rewrite(project_copy, lambda loaded: loaded["sensitivity"].update(delivery_fee_usd_per_order=[0.0, 4.99]))
    with pytest.raises(ConfigurationError, match="base value"):
        load_project(project_copy)


def test_run_cost_matches_hand_arithmetic(costs) -> None:
    cost = run_cost(_row(), costs)
    picker_rate, driver_rate = 18.74, 24.28
    assert cost.amounts["packing_labor"] == pytest.approx(picker_rate * 120 / 60)
    assert cost.amounts["picker_wages"] == pytest.approx(picker_rate * (600 + 30 - 120) / 60)
    assert cost.amounts["driver_wages"] == pytest.approx(driver_rate * 300 / 60)
    assert cost.amounts["paid_idle_time"] == pytest.approx(driver_rate * 200 / 60)
    assert cost.amounts["fuel"] == pytest.approx(120 / 24.0 * 3.305)
    assert cost.amounts["vehicle_maintenance"] == pytest.approx(120 * 0.117)
    assert cost.amounts["insurance"] == pytest.approx(2 * 2098 / 365)
    assert cost.amounts["vehicle_depreciation_or_leasing"] == pytest.approx(2 * 4422 / 365)
    assert cost.amounts["vehicle_license_registration_taxes"] == pytest.approx(2 * 802 / 365)
    for name in ("order_staging", "store_operating_overhead", "dispatch_technology", "administrative_overhead", "customer_support"):
        assert cost.amounts[name] is None
    assert cost.total == pytest.approx(sum(value for value in cost.amounts.values() if value is not None))
    fixed = picker_rate * 600 / 60 + driver_rate * 480 / 60 + 2 * (2098 + 4422 + 802) / 365
    assert cost.fixed_total == pytest.approx(fixed)
    assert cost.variable_total == pytest.approx(picker_rate * 30 / 60 + driver_rate * 20 / 60 + 120 / 24.0 * 3.305 + 120 * 0.117)


def test_changing_configuration_recalculates_costs(costs) -> None:
    base = run_cost(_row(), costs)
    dearer = run_cost(_row(), _with_parameter(costs, "gasoline_usd_per_gallon", 6.61))
    assert dearer.amounts["fuel"] == pytest.approx(2 * base.amounts["fuel"])
    assert dearer.total - base.total == pytest.approx(base.amounts["fuel"])
    burdened = run_cost(_row(), _with_parameter(costs, "labor_burden_multiplier", 1.4287))
    for name in ("picker_wages", "packing_labor", "driver_wages", "paid_idle_time"):
        assert burdened.amounts[name] == pytest.approx(1.4287 * base.amounts[name])
    assert burdened.amounts["fuel"] == pytest.approx(base.amounts["fuel"])
    overtime = run_cost(_row(), _with_parameter(costs, "overtime_pay_multiplier", 1.5))
    assert overtime.total - base.total == pytest.approx(0.5 * (18.74 * 30 + 24.28 * 20) / 60)
    assert overtime.fixed_total == pytest.approx(base.fixed_total)


def test_daily_amount_is_included_as_fixed_and_not_estimated_is_excluded(costs) -> None:
    base = run_cost(_row(), costs)
    added = run_cost(_row(), _with_component(costs, "customer_support", "daily_amount", 50.0))
    assert added.total == pytest.approx(base.total + 50.0)
    assert added.fixed_total == pytest.approx(base.fixed_total + 50.0)
    dropped = run_cost(_row(), _with_component(costs, "fuel", "not_estimated"))
    assert dropped.amounts["fuel"] is None
    assert dropped.total == pytest.approx(base.total - base.amounts["fuel"])
    assert dropped.variable_total == pytest.approx(base.variable_total - base.amounts["fuel"])


def test_revenue_and_break_even() -> None:
    revenue = revenue_per_completed_order(_row(), 9.99, 0.25)
    assert revenue == pytest.approx(9.99 + 0.25 * 4000 / 80)
    assert revenue_per_completed_order(_row(orders_completed=0), 9.99, 0.25) == 0.0
    assert break_even_orders(1000.0, 12.0, 2.0) == pytest.approx(100.0)
    assert break_even_orders(1000.0, 2.0, 2.0) is None
    assert break_even_orders(1000.0, 1.0, 2.0) is None


def test_outputs_are_consistent(costs) -> None:
    summary = _summary()
    runs = price_runs(summary, costs)
    component_columns = [column for column in runs.columns if column.startswith("component_")]
    parts = runs[component_columns].astype(float).sum(axis=1)
    assert runs["total_operating_cost_usd"].to_numpy(dtype=float) == pytest.approx(parts.to_numpy(dtype=float))
    assert runs["monthly_operating_cost_usd"].to_numpy() == pytest.approx(30 * runs["total_operating_cost_usd"].to_numpy())
    breakdown = cost_breakdown(summary, costs)
    for (_scenario, _strategy), group in breakdown.groupby(["scenario", "strategy_id"]):
        parts = group[(group["component"] != "total_estimated_operating_cost") & group["included_in_total"]]
        total = group[group["component"] == "total_estimated_operating_cost"].iloc[0]
        assert parts["daily_cost_mean_usd"].astype(float).sum() == pytest.approx(float(total["daily_cost_mean_usd"]), abs=1e-3)
        missing = group[~group["included_in_total"]]
        assert set(missing["component"]) == {"order_staging", "store_operating_overhead", "dispatch_technology", "administrative_overhead", "customer_support"}
        assert missing["daily_cost_mean_usd"].eq("").all()
        assert missing["data_class"].eq("not_estimated").all()
        formula_rows = group[group["method"] == "formula"]
        assert formula_rows["parameter_values"].str.len().gt(0).all()
        assert formula_rows["parameter_bases"].str.len().gt(0).all()
    comparison = strategy_cost_comparison(runs)
    miles = comparison[(comparison["metric"] == "driver_miles") & (comparison["strategy_id"] == "zone_based")].iloc[0]
    assert miles["paired_diff_vs_store_anchored_mean"] == pytest.approx(40.0)
    revenue_rows = comparison[comparison["metric"].str.contains("revenue")]
    assert revenue_rows["revenue_basis"].eq("assumed").all()
    grid = break_even_analysis(summary, costs)
    assert len(grid) == 3 * len(costs.sensitivity["delivery_fee_usd_per_order"]) * len(costs.sensitivity["basket_margin_share"])
    assert grid.groupby("strategy_id")["base_case"].sum().eq(1).all()
    assert grid["revenue_basis"].eq("assumed").all()
    zero = grid[(grid["delivery_fee_usd_per_order"] == 0.0) & (grid["basket_margin_share"] == 0.0)]
    assert zero["break_even_status"].eq("no_positive_contribution").all()
    base = grid[grid["base_case"] & (grid["strategy_id"] == "store_anchored")].iloc[0]
    expected = base["fixed_daily_cost_usd"] / (base["assumed_revenue_per_completed_order_usd"] - base["variable_cost_per_completed_order_usd"])
    assert base["break_even_completed_orders_per_day"] == pytest.approx(expected, abs=0.06)


def test_summary_without_phase7_mileage_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "simulation_summary.csv"
    _summary().drop(columns=["driver_miles"]).to_csv(path, index=False)
    with pytest.raises(ProjectError, match="Re-run Phase 7"):
        read_simulation_summary(path)
    frame = _summary()
    frame.loc[0, "data_class"] = "synthetic"
    frame.to_csv(path, index=False)
    with pytest.raises(ProjectError, match="simulated_result"):
        read_simulation_summary(path)


def test_distances_follow_the_fastest_path() -> None:
    graph = nx.MultiDiGraph()
    for node in "ABC":
        graph.add_node(node, x=0.0, y=0.0)
    graph.add_edge("A", "C", travel_time_seconds=600.0, length=1000.0)
    graph.add_edge("A", "B", travel_time_seconds=60.0, length=2000.0)
    graph.add_edge("B", "C", travel_time_seconds=60.0, length=2000.0)
    graph.add_edge("A", "B", travel_time_seconds=30.0, length=1500.0)
    times = NodeTimes.from_graph(graph)
    assert times.time("A", "C") == pytest.approx(1.5)
    assert times.miles("A", "C") == pytest.approx(3500.0 / METERS_PER_MILE)
    assert times.miles("A", "A") == 0.0
    assert times.miles("C", "A") == float("inf")
    assert times.scaled(2.0).miles("A", "C") == pytest.approx(times.miles("A", "C"))
    graph.add_edge("C", "A", travel_time_seconds=60.0)
    with pytest.raises(ProjectError, match="no length"):
        NodeTimes.from_graph(graph)


def test_run_phase8_writes_every_output(tmp_path: Path) -> None:
    root = tmp_path / "proj"
    shutil.copytree(PROJECT_ROOT / "config", root / "config")
    table = root / "results" / "tables"
    table.mkdir(parents=True)
    _summary(scenarios=("low", "medium"), replications=3).to_csv(table / "simulation_summary.csv", index=False)
    result = run_phase8(root)
    assert result["runs_priced"] == 18
    for path in result["outputs"].values():
        assert Path(path).is_file()
    page = Path(result["outputs"]["financial_summary"]).read_text(encoding="utf-8")
    assert "assumed" in page and "not estimated" in page and "bls_oes_wages" in page
