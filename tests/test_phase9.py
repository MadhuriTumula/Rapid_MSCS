"""Phase 9 comparison: shared demand, labeled references, and traceable costs."""

import shutil
from pathlib import Path

import pandas as pd
import pytest
import yaml

from economics.phase8 import break_even_analysis, price_runs, strategy_cost_comparison
from evaluation.comparison import UNAVAILABLE_SERVICE, build_comparison
from evaluation.phase9 import run_phase9
from utils.config import STRATEGY_IDS, load_project
from utils.exceptions import ConfigurationError, ProjectError

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def project():
    return load_project(PROJECT_ROOT)


def _activity(**overrides) -> dict:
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
        "basket_value_received_usd": 5000.0,
        "sla_target_minutes": 45.0,
        "order_seed": "11/1",
        "data_class": "simulated_result",
    }
    row.update(overrides)
    return row


def _summary() -> pd.DataFrame:
    rows = []
    for replication in (1, 2):
        for offset, strategy in enumerate(STRATEGY_IDS):
            rows.append(
                _activity(
                    run_id=f"medium-{strategy}-r{replication:02d}",
                    strategy_id=strategy,
                    replication=replication,
                    driver_miles=120.0 + 10.0 * offset,
                    orders_completed=80 + replication,
                    basket_value_delivered_usd=4000.0 + 50.0 * replication,
                )
            )
    return pd.DataFrame(rows)


def _performance(summary: pd.DataFrame) -> pd.DataFrame:
    metrics = {
        "orders_received": "orders_received",
        "orders_completed": "orders_completed",
        "orders_unserved": None,
        "mean_fulfillment_minutes": 12.0,
        "p90_fulfillment_minutes": 20.0,
        "mean_delivery_minutes": 6.0,
        "sla_share_of_received": 0.5,
        "driver_utilization_share": 0.4,
        "orders_per_driver_hour": 2.0,
        "picker_utilization_share": 0.55,
        "mean_order_wait_minutes": 4.0,
    }
    rows = []
    for (scenario, strategy), group in summary.groupby(["scenario", "strategy_id"], sort=False):
        for metric, source in metrics.items():
            if metric == "orders_unserved":
                value = float(group["orders_received"].mean() - group["orders_completed"].mean())
            elif isinstance(source, str):
                value = float(group[source].mean())
            else:
                value = source
            rows.append(
                {
                    "scenario": scenario,
                    "strategy_id": strategy,
                    "metric": metric,
                    "mean": value,
                    "ci95_low": value,
                    "ci95_high": value,
                    "paired_diff_vs_store_anchored_mean": "" if strategy == "store_anchored" else 0.0,
                }
            )
    return pd.DataFrame(rows)


def _coverage() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"record_type": "assignment", "store_id": "", "threshold_minutes": 20, "households": 99, "household_share": 0.99},
            {"record_type": "run", "store_id": "", "threshold_minutes": "", "households": 100, "household_share": ""},
            {
                "record_type": "threshold_coverage",
                "store_id": "any_store",
                "threshold_minutes": 20,
                "households": 99,
                "household_share": 0.99,
                "population_share": 0.5,
            },
        ]
    )


def _inputs(costs):
    summary = _summary()
    return (
        summary,
        _performance(summary),
        strategy_cost_comparison(price_runs(summary, costs)),
        break_even_analysis(summary, costs),
        _coverage(),
    )


def _notes():
    return {strategy: f"{strategy} rule" for strategy in STRATEGY_IDS}


def test_simulated_rows_share_demand_and_match_phase8(project) -> None:
    summary, performance, costs_table, break_even, coverage = _inputs(project.costs)
    table = build_comparison(
        summary, performance, costs_table, break_even, coverage, project.costs, project.comparison, 45.0, _notes()
    )
    simulated = table[table["strategy_role"] == "simulated_strategy"]
    assert simulated["orders_received"].nunique() == 1
    assert simulated["coverage_percentage"].nunique() == 1
    retailer = table[table["strategy_id"] == "retailer_operated"].iloc[0]
    anchored = table[table["strategy_id"] == "store_anchored"].iloc[0]
    assert retailer["average_delivery_time_minutes"] == anchored["average_delivery_time_minutes"]
    assert retailer["sla_attainment"] == anchored["sla_attainment"]
    assert retailer["cost_per_completed_order_usd"] > anchored["cost_per_completed_order_usd"]
    assert retailer["service_availability"] == "estimated_from_store_anchored_simulation"
    third = table[table["strategy_id"] == "third_party_delivery"].iloc[0]
    assert all(third[column] == "" or pd.isna(third[column]) for column in UNAVAILABLE_SERVICE)
    assert third["service_data_class"] == "unavailable"
    assert third["orders_received"] == anchored["orders_received"]


def test_third_party_cost_is_store_labor_plus_the_fee(project) -> None:
    summary, performance, costs_table, break_even, coverage = _inputs(project.costs)
    table = build_comparison(
        summary, performance, costs_table, break_even, coverage, project.costs, project.comparison, 45.0, _notes()
    )
    third = table[table["strategy_id"] == "third_party_delivery"].iloc[0]
    completed = float(summary[summary["strategy_id"] == "store_anchored"]["orders_completed"].mean())
    store_labor = 18.74 * (600.0 + 30.0) / 60.0
    expected = store_labor + 9.99 * completed
    assert third["total_operating_cost_usd"] == pytest.approx(expected, abs=0.01)
    assert third["partner_payment_usd_per_completed_order"] == 9.99
    assert "driver" not in str(third["cost_availability"])


def test_mixed_demand_is_rejected(project) -> None:
    summary, performance, costs_table, break_even, coverage = _inputs(project.costs)
    summary.loc[0, "orders_received"] = 999
    with pytest.raises(ProjectError, match="mixed demand"):
        build_comparison(summary, performance, costs_table, break_even, coverage, project.costs, project.comparison, 45.0, _notes())


def test_stale_phase8_table_is_rejected(project) -> None:
    summary, performance, costs_table, break_even, coverage = _inputs(project.costs)
    costs_table.loc[costs_table["metric"] == "cost_per_completed_order_usd", "mean"] = 1.0
    with pytest.raises(ProjectError, match="Re-run Phase 8"):
        build_comparison(summary, performance, costs_table, break_even, coverage, project.costs, project.comparison, 45.0, _notes())


def test_partner_payment_cannot_be_an_invented_rate(project_copy: Path) -> None:
    path = project_copy / "config" / "comparison.yaml"
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    loaded["references"]["third_party_delivery"]["partner_payment"] = "platform_commission"
    path.write_text(yaml.safe_dump(loaded, sort_keys=False), encoding="utf-8")
    with pytest.raises(ConfigurationError, match="customer_delivery_fee"):
        load_project(project_copy)


def test_labor_burden_must_name_a_retrieved_source(project_copy: Path) -> None:
    path = project_copy / "config" / "comparison.yaml"
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    loaded["references"]["retailer_operated"]["labor_burden_source_id"] = "openstreetmap"
    path.write_text(yaml.safe_dump(loaded, sort_keys=False), encoding="utf-8")
    with pytest.raises(ConfigurationError, match="retrieved dataset"):
        load_project(project_copy)


def test_run_phase9_writes_the_three_outputs(tmp_path: Path) -> None:
    root = tmp_path / "proj"
    shutil.copytree(PROJECT_ROOT / "config", root / "config")
    for relative in (
        "results/tables/simulation_summary.csv",
        "results/tables/strategy_performance.csv",
        "results/tables/strategy_cost_comparison.csv",
        "results/tables/break_even_analysis.csv",
        "results/tables/coverage_summary.csv",
    ):
        destination = root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(PROJECT_ROOT / relative, destination)
    result = run_phase9(root)
    assert result["rows"] == 15
    for path in result["outputs"].values():
        assert Path(path).is_file()
    report = Path(result["outputs"]["strategy_comparison_report"]).read_text(encoding="utf-8")
    assert "unavailable" in report
    assert "not a measured operation" in report
    page = Path(result["outputs"]["strategy_comparison_charts"]).read_text(encoding="utf-8")
    assert page.count("<svg") == 5
    assert "Third-party reference" in page
