"""Configuration loading and rejection tests."""

import csv
from pathlib import Path

import pytest
import yaml

from utils.config import load_project
from utils.data_classes import DataClass
from utils.exceptions import ConfigurationError

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REGISTER_FIELDS = (
    "id",
    "dataset_name",
    "source_organization",
    "source_url",
    "date_accessed",
    "geographic_coverage",
    "data_year",
    "license_or_usage",
    "processing_performed",
    "known_limitations",
    "status",
    "data_class",
    "intended_use",
)


def _normalized(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, DataClass):
        return value.value
    return " ".join(str(value).split())


def _rewrite(project_copy: Path, file_name: str, mutate) -> None:
    path = project_copy / "config" / file_name
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    mutate(loaded)
    path.write_text(yaml.safe_dump(loaded, sort_keys=False), encoding="utf-8")


def test_real_project_configuration_loads() -> None:
    config = load_project(PROJECT_ROOT)
    assert config.project_root == PROJECT_ROOT
    assert config.study_area.status == "boundary_defined"
    assert config.study_area.boundary_relative_path == "data/processed/boundaries/study_area.geojson"
    assert config.study_area.selection.selected_names == (
        "North Buckhead",
        "Buckhead Forest",
        "Buckhead Heights",
        "Buckhead Village",
    )
    assert config.study_area.storage_crs == "EPSG:4326"
    assert config.study_area.analysis_crs == "EPSG:32616"
    assert config.study_area.analysis_crs_status == "verified"
    assert tuple(
        item.osm_id for item in config.study_area.store_collection.confirmed_stores
    ) == ("5735187122", "9453819821", "5899746387")
    assert tuple(
        item.osm_id for item in config.study_area.store_collection.excluded_stores
    ) == ("8715823269",)
    assert config.study_area.geography.county_geoid == "13121"
    assert config.demand.random_seed == 20261130
    assert config.demand.scenario_names == ("low", "medium", "high")
    assert config.demand.mean_orders_per_scenario == (("low", 0.02), ("medium", 0.05), ("high", 0.10))
    assert len(config.demand.hourly_arrival_weights) == 24
    assert config.demand.households.demand_weight_rule == "uniform_one"
    assert config.demand.orders.arrival_process == "poisson_per_household"
    assert config.service.travel_time_thresholds_minutes == (10, 15, 20, 30)
    assert config.service.assignment_threshold_minutes == 20
    assert config.service.max_household_share == 0.4
    assert tuple(item.id for item in config.operations.strategies) == (
        "store_anchored",
        "zone_based",
        "dynamic_repositioning",
    )
    assert config.operations.driver_count == 8
    assert config.operations.shift_start_hour == 8
    assert config.operations.shift_end_hour == 21
    assert config.operations.driver_capacity_orders == 1
    assert config.operations.max_batch_orders == 3
    assert config.dispatch.data_class is DataClass.ASSUMED_INPUT
    assert config.dispatch.scenarios == ("low", "medium", "high")
    assert config.dispatch.epoch_minutes == 2
    assert config.dispatch.solver.name == "scipy_milp_highs"
    assert config.operations.zones.zone_count == 2
    assert config.simulation.horizon_hours == 24
    assert config.simulation.replications == 10
    assert config.simulation.store_operations.pickers_per_store == 2
    assert config.simulation.dispatch_method == "milp_batch"
    assert config.simulation.traffic_multiplier is None
    assert config.costs.value("gasoline_usd_per_gallon") == 3.305
    assert config.costs.parameters["driver_hourly_wage_usd"].source_id == "bls_oes_wages"
    assert config.costs.parameters["delivery_fee_usd_per_order"].basis == "assumed"
    assert config.costs.component("order_staging").method == "not_estimated"
    assert config.costs.component("order_staging").daily_amount_usd is None
    retrieved = {
        item.id: item for item in config.data_sources.datasets if item.status == "retrieved"
    }
    assert set(retrieved) == {
        "openstreetmap_supermarkets",
        "atlanta_neighborhoods",
        "acs_5_year",
        "tiger_line_block_groups",
        "openstreetmap_drive_network",
        "openstreetmap_buildings",
        "bls_oes_wages",
        "eia_fuel_prices",
        "bls_ecec",
        "aaa_driving_costs",
    }
    assert retrieved["bls_oes_wages"].data_year == "2025"
    assert retrieved["atlanta_neighborhoods"].date_accessed == "2026-11-30"
    assert retrieved["acs_5_year"].data_year == "2024"
    assert retrieved["tiger_line_block_groups"].data_year == "2024"
    assert config.data_sources.dataset("openstreetmap").date_accessed is None


def test_data_source_register_matches_configuration() -> None:
    config = load_project(PROJECT_ROOT)
    with (PROJECT_ROOT / "documentation" / "data_sources.csv").open(
        encoding="utf-8", newline=""
    ) as handle:
        rows = list(csv.DictReader(handle))
    assert [row["id"] for row in rows] == [item.id for item in config.data_sources.datasets]
    for row, dataset in zip(rows, config.data_sources.datasets, strict=True):
        for field in REGISTER_FIELDS:
            assert row[field] == _normalized(getattr(dataset, field))


def test_missing_file_is_rejected(project_copy: Path) -> None:
    (project_copy / "config" / "costs.yaml").unlink()
    with pytest.raises(ConfigurationError, match="Missing configuration file"):
        load_project(project_copy)


def test_empty_file_is_rejected(project_copy: Path) -> None:
    (project_copy / "config" / "demand.yaml").write_text("", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="empty"):
        load_project(project_copy)


def test_unknown_key_is_rejected(project_copy: Path) -> None:
    def add_key(loaded: dict) -> None:
        loaded["invented_boundary"] = "no"

    _rewrite(project_copy, "study_area.yaml", add_key)
    with pytest.raises(ConfigurationError, match="unexpected"):
        load_project(project_copy)


def test_boundary_path_cannot_escape_the_project(project_copy: Path) -> None:
    def escape(loaded: dict) -> None:
        loaded["status"] = "boundary_defined"
        loaded["boundary_relative_path"] = "../outside.geojson"

    _rewrite(project_copy, "study_area.yaml", escape)
    with pytest.raises(ConfigurationError, match="cannot be absolute"):
        load_project(project_copy)


def test_fips_codes_must_join(project_copy: Path) -> None:
    def break_geoid(loaded: dict) -> None:
        loaded["geography"]["county_geoid"] = "99999"

    _rewrite(project_copy, "study_area.yaml", break_geoid)
    with pytest.raises(ConfigurationError, match="county_geoid"):
        load_project(project_copy)


def test_retrieved_source_requires_an_access_date(project_copy: Path) -> None:
    def mark_retrieved(loaded: dict) -> None:
        loaded["datasets"][0]["status"] = "retrieved"
        loaded["datasets"][0]["processing_performed"] = "downloaded"

    _rewrite(project_copy, "data_sources.yaml", mark_retrieved)
    with pytest.raises(ConfigurationError, match="date_accessed"):
        load_project(project_copy)


def test_pick_time_must_match_the_item_formula(project_copy: Path) -> None:
    def mismatch(loaded: dict) -> None:
        loaded["pick_time_minutes"]["low"] = 99

    _rewrite(project_copy, "demand.yaml", mismatch)
    with pytest.raises(ConfigurationError, match="pick_time"):
        load_project(project_copy)


def test_driver_capacity_stays_at_one_order(project_copy: Path) -> None:
    def extra(loaded: dict) -> None:
        loaded["driver_capacity_orders"] = 2

    _rewrite(project_copy, "operations.yaml", extra)
    with pytest.raises(ConfigurationError, match="simultaneous"):
        load_project(project_copy)


def test_batch_size_is_limited_to_three_orders(project_copy: Path) -> None:
    def oversize(loaded: dict) -> None:
        loaded["max_batch_orders"] = 4

    _rewrite(project_copy, "operations.yaml", oversize)
    with pytest.raises(ConfigurationError, match="max_batch_orders"):
        load_project(project_copy)


def test_dispatch_output_names_are_fixed(project_copy: Path) -> None:
    def rename(loaded: dict) -> None:
        loaded["outputs"]["dispatch_results"] = "results/tables/other.csv"

    _rewrite(project_copy, "dispatch.yaml", rename)
    with pytest.raises(ConfigurationError):
        load_project(project_copy)


def test_not_estimated_cost_cannot_contain_an_amount(project_copy: Path) -> None:
    def add_amount(loaded: dict) -> None:
        loaded["components"]["customer_support"]["daily_amount_usd"] = 15

    _rewrite(project_copy, "costs.yaml", add_amount)
    with pytest.raises(ConfigurationError, match="daily_amount_usd must be null"):
        load_project(project_copy)
