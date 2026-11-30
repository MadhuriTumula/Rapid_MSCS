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
    assert config.study_area.status == "boundary_not_defined"
    assert config.study_area.boundary_relative_path is None
    assert config.study_area.boundary_path is None
    assert config.study_area.storage_crs == "EPSG:4326"
    assert config.study_area.analysis_crs == "EPSG:32616"
    assert config.study_area.analysis_crs_status == "pending_phase1_verification"
    assert config.study_area.geography.county_geoid == "13121"
    assert config.demand.random_seed == 20261130
    assert config.demand.scenario_names == ("low", "medium", "high")
    assert config.demand.mean_orders_per_scenario is None
    assert config.demand.hourly_arrival_weights is None
    assert tuple(item.id for item in config.operations.strategies) == (
        "store_anchored",
        "zone_based",
        "dynamic_repositioning",
    )
    assert config.operations.driver_count is None
    assert config.simulation.horizon_hours is None
    assert config.simulation.traffic_multiplier is None
    assert config.costs.sourcing_status == "not_sourced"
    assert all(amount is None for _name, amount in config.costs.components)
    assert config.costs.amount("fuel") is None
    assert all(item.date_accessed is None for item in config.data_sources.datasets)
    assert all(item.status != "retrieved" for item in config.data_sources.datasets)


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


def test_unsourced_cost_cannot_contain_an_amount(project_copy: Path) -> None:
    def add_wage(loaded: dict) -> None:
        loaded["components"]["driver_wages"] = 15

    _rewrite(project_copy, "costs.yaml", add_wage)
    with pytest.raises(ConfigurationError, match="not_sourced"):
        load_project(project_copy)
