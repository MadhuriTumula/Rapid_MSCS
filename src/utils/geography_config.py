"""Phase 2 geographic configuration.

This file is separate from the study-area parser. The study boundary stays in
``study_area.yaml``. Network, census, and building choices stay here.
"""

from dataclasses import dataclass
from pathlib import Path

from utils.config import (
    _exact_keys,
    _https_url,
    _mapping,
    _positive_number,
    _string,
    _string_tuple,
)
from utils.data_classes import DataClass
from utils.exceptions import ConfigurationError
from utils.paths import resolve_inside


@dataclass(frozen=True)
class CensusTable:
    id: str
    url: str


@dataclass(frozen=True)
class GeographyConfig:
    data_class: DataClass
    buffer_meters: float
    max_snap_meters: float
    network_type: str
    fallback_speed_kph: dict[str, float]
    network_note: str
    census_year: str
    census_product: str
    state_fips: str
    county_fips: str
    block_group_prefix: str
    api_note: str
    tables: tuple[CensusTable, ...]
    tiger_year: str
    tiger_url: str
    tiger_source_crs: str
    residential_values: tuple[str, ...]
    residential_use_values: tuple[str, ...]
    output_paths: dict[str, str]

    def resolved_outputs(self, project_root: Path) -> dict[str, Path]:
        return {
            name: resolve_inside(project_root, relative, where=f"geography.outputs.{name}")
            for name, relative in self.output_paths.items()
        }


def parse_geography(raw: object, project_root: Path) -> GeographyConfig:
    """Validate ``config/geography.yaml``."""
    data = _mapping(raw, "geography.yaml")
    _exact_keys(data, {"data_class", "network", "census", "tiger", "buildings", "outputs"}, "geography.yaml")
    network = _mapping(data["network"], "network")
    _exact_keys(
        network,
        {"buffer_meters", "max_snap_meters", "network_type", "fallback_speed_kph", "note"},
        "network",
    )
    speeds_raw = _mapping(network["fallback_speed_kph"], "fallback_speed_kph")
    if "default" not in speeds_raw:
        raise ConfigurationError("fallback_speed_kph must include default")
    speeds = {
        _string(key, "fallback speed class"): _positive_number(value, f"fallback_speed_kph.{key}")
        for key, value in speeds_raw.items()
    }
    census = _mapping(data["census"], "census")
    _exact_keys(
        census,
        {"year", "product", "state_fips", "county_fips", "block_group_prefix", "api_note", "tables"},
        "census",
    )
    tables_raw = census["tables"]
    if not isinstance(tables_raw, list) or not tables_raw:
        raise ConfigurationError("census.tables must be a non-empty list")
    tables = tuple(_parse_table(item, index) for index, item in enumerate(tables_raw))
    table_ids = [item.id for item in tables]
    if len(set(table_ids)) != len(table_ids):
        raise ConfigurationError("census table ids must be unique")
    tiger = _mapping(data["tiger"], "tiger")
    _exact_keys(tiger, {"year", "url", "source_crs"}, "tiger")
    buildings = _mapping(data["buildings"], "buildings")
    _exact_keys(buildings, {"residential_values", "residential_use_values"}, "buildings")
    outputs = _mapping(data["outputs"], "geography.outputs")
    expected_outputs = {
        "road_network",
        "road_nodes",
        "road_edges",
        "network_summary",
        "store_snap",
        "block_groups",
        "acs_demographics",
        "acs_unmatched",
        "residential_buildings",
        "building_summary",
        "demographic_map",
        "road_map",
        "raw_tiger",
        "raw_acs_dir",
        "raw_buildings",
    }
    _exact_keys(outputs, expected_outputs, "geography.outputs")
    output_paths = {
        key: _string(outputs[key], f"geography.outputs.{key}") for key in sorted(expected_outputs)
    }
    for key, relative in output_paths.items():
        resolve_inside(project_root, relative, where=f"geography.outputs.{key}")
    state_fips = _string(census["state_fips"], "census.state_fips")
    county_fips = _string(census["county_fips"], "census.county_fips")
    prefix = _string(census["block_group_prefix"], "census.block_group_prefix")
    if not prefix.startswith(f"1500000US{state_fips}{county_fips}"):
        raise ConfigurationError(
            "block_group_prefix must start with 1500000US plus the state and county FIPS codes"
        )
    try:
        data_class = DataClass.parse(data["data_class"], where="geography.yaml")
    except ValueError as exc:
        raise ConfigurationError(str(exc)) from exc
    if data_class is not DataClass.ASSUMED_INPUT:
        raise ConfigurationError("geography.yaml data_class must be assumed_input")
    network_type = _string(network["network_type"], "network.network_type")
    if network_type != "drive":
        raise ConfigurationError("network_type must be drive")
    return GeographyConfig(
        data_class=data_class,
        buffer_meters=_positive_number(network["buffer_meters"], "buffer_meters"),
        max_snap_meters=_positive_number(network["max_snap_meters"], "max_snap_meters"),
        network_type=network_type,
        fallback_speed_kph=speeds,
        network_note=_string(network["note"], "network.note"),
        census_year=_string(census["year"], "census.year"),
        census_product=_string(census["product"], "census.product"),
        state_fips=state_fips,
        county_fips=county_fips,
        block_group_prefix=prefix,
        api_note=_string(census["api_note"], "census.api_note"),
        tables=tables,
        tiger_year=_string(tiger["year"], "tiger.year"),
        tiger_url=_https_url(tiger["url"], "tiger.url"),
        tiger_source_crs=_string(tiger["source_crs"], "tiger.source_crs"),
        residential_values=_string_tuple(buildings["residential_values"], "residential_values"),
        residential_use_values=_string_tuple(
            buildings["residential_use_values"], "residential_use_values"
        ),
        output_paths=output_paths,
    )


def _parse_table(raw: object, index: int) -> CensusTable:
    where = f"census.tables[{index}]"
    data = _mapping(raw, where)
    _exact_keys(data, {"id", "url"}, where)
    return CensusTable(
        id=_string(data["id"], f"{where}.id"),
        url=_https_url(data["url"], f"{where}.url"),
    )
