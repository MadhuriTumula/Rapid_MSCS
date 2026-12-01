"""Phase 10 summaries: repeated runs, labeled references, and the staffing rule."""

from pathlib import Path

import pandas as pd
import pytest
import yaml

from evaluation.sensitivity import aggregate, rank_impacts, select_optimization
from simulation.fulfillment import _reposition_this_round
from utils.config import load_project
from utils.exceptions import ConfigurationError, ProjectError

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _observation(factor, level, strategy, replication, sla, cost, **extra):
    row = {
        "factor": factor,
        "level": level,
        "level_value": level,
        "unit": "test",
        "baseline_level": "medium",
        "strategy_id": strategy,
        "replication": replication,
        "basis": "simulated",
        "sla_share_of_received": sla,
        "orders_completed": 100,
        "orders_unserved": 10,
        "mean_fulfillment_minutes": 20,
        "p90_fulfillment_minutes": 40,
        "driver_utilization_share": 0.4,
        "picker_utilization_share": 0.8,
        "orders_per_driver_hour": 2,
        "cost_per_completed_order_usd": cost,
        "total_operating_cost_usd": cost * 100,
        "fixed_cost_usd": 500,
        "basket_value_delivered_usd": 4000,
        "orders_received": 110,
        "household_coverage_share": 0.99,
        "solver_seconds": 0.1,
        "rounds": 10,
        "rounds_not_optimal": 0,
        "runtime_seconds": 0.2,
    }
    row.update(extra)
    return row


def _frame():
    rows = []
    for replication in (1, 2):
        rows.append(_observation("picking_capacity", "medium", "store_anchored", replication, 0.20, 14.0))
        rows.append(_observation("picking_capacity", "high", "store_anchored", replication, 0.80, 12.0))
        rows.append(_observation("driver_wages", "medium", "store_anchored", replication, 0.20, 14.0, basis="repriced"))
        rows.append(_observation("driver_wages", "high", "store_anchored", replication, 0.20, 18.0, basis="repriced"))
    return pd.DataFrame(rows)


def test_one_replication_is_rejected(project=None) -> None:
    frame = pd.DataFrame([_observation("picking_capacity", "medium", "store_anchored", 1, 0.2, 14.0)])
    with pytest.raises(ProjectError, match="at least two"):
        aggregate(frame, load_project(PROJECT_ROOT).costs)


def test_wage_change_moves_cost_and_not_service() -> None:
    results = aggregate(_frame(), load_project(PROJECT_ROOT).costs)
    wages = results[(results["factor"] == "driver_wages") & (results["level"] == "high")]
    assert float(wages[wages["metric"] == "sla_share_of_received"].iloc[0]["difference_from_baseline"]) == 0
    assert float(wages[wages["metric"] == "cost_per_completed_order_usd"].iloc[0]["difference_from_baseline"]) == pytest.approx(4)
    ranked = rank_impacts(results, "sla_share_of_received")
    picking = ranked[ranked["factor"] == "picking_capacity"].iloc[0]
    assert picking["level"] == "high"
    assert float(picking["absolute_difference"]) == pytest.approx(0.6)
    assert picking["interval_excludes_zero"] == "True"


def test_infeasible_search_is_not_called_feasible() -> None:
    frame = pd.DataFrame(
        [
            {"pickers_per_store": 2, "driver_count": 8, "strategy_id": "store_anchored", "is_baseline": True, "sla_share_of_received": 0.18, "cost_per_completed_order_usd": 14.0},
            {"pickers_per_store": 6, "driver_count": 8, "strategy_id": "store_anchored", "is_baseline": False, "sla_share_of_received": 0.70, "cost_per_completed_order_usd": 20.0},
        ]
    )
    chosen = select_optimization(frame, 0.80)
    selected = chosen[chosen["selected"]].iloc[0]
    assert selected["selection_rule"] == "no_grid_point_meets_the_sla_rule"
    assert not bool(selected["meets_sla_rule"])
    assert int(selected["pickers_per_store"]) == 6
    assert selected["baseline_cost_is_lower"]
    feasible = select_optimization(
        pd.DataFrame(
            [
                {"pickers_per_store": 2, "driver_count": 8, "strategy_id": "store_anchored", "is_baseline": True, "sla_share_of_received": 0.90, "cost_per_completed_order_usd": 10.0},
                {"pickers_per_store": 6, "driver_count": 12, "strategy_id": "store_anchored", "is_baseline": False, "sla_share_of_received": 0.95, "cost_per_completed_order_usd": 15.0},
            ]
        ),
        0.80,
    )
    assert int(feasible[feasible["selected"]].iloc[0]["pickers_per_store"]) == 2


def test_reposition_rounds_default_to_every_round() -> None:
    assert _reposition_this_round(True, 0, 1)
    assert not _reposition_this_round(True, 1, 2)
    assert _reposition_this_round(True, 2, 2)
    assert not _reposition_this_round(False, 0, 1)


def test_experiment_configuration_matches_the_baseline() -> None:
    config = load_project(PROJECT_ROOT)
    assert config.experiments.replications >= 2
    assert set(config.experiments.factors) == {
        "daily_order_volume",
        "hourly_demand_distribution",
        "number_of_stores",
        "number_of_drivers",
        "driver_wages",
        "picker_wages",
        "fuel_prices",
        "picking_capacity",
        "picking_time",
        "travel_time_thresholds",
        "traffic_multiplier",
        "batch_size",
        "driver_repositioning_frequency",
        "store_capacity",
    }
    assert config.experiments.factors["driver_wages"].baseline_value == config.costs.value("driver_hourly_wage_usd")


def test_single_replication_configuration_is_rejected(project_copy: Path) -> None:
    path = project_copy / "config" / "experiments.yaml"
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    loaded["replications"] = 1
    path.write_text(yaml.safe_dump(loaded, sort_keys=False), encoding="utf-8")
    with pytest.raises(ConfigurationError, match="replications"):
        load_project(project_copy)
