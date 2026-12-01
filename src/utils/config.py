"""Load and validate YAML configuration.

Parameters live in ``config/``. This module rejects a missing file, an empty
file, and an unknown key. An explicit null means the value has not been set.
It does not mean zero, and it is not replaced with a default.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from utils.data_classes import DataClass
from utils.exceptions import ConfigurationError, ProjectRootError
from utils.paths import find_project_root, resolve_inside

STUDY_AREA_FILE = "study_area.yaml"
DATA_SOURCES_FILE = "data_sources.yaml"
DEMAND_FILE = "demand.yaml"
OPERATIONS_FILE = "operations.yaml"
SIMULATION_FILE = "simulation.yaml"
COSTS_FILE = "costs.yaml"
LOGGING_FILE = "logging.yaml"
SERVICE_FILE = "service.yaml"
DISPATCH_FILE = "dispatch.yaml"

SCENARIO_NAMES = ("low", "medium", "high")
STRATEGY_IDS = ("store_anchored", "zone_based", "dynamic_repositioning")
STRATEGY_FLAGS = {
    "store_anchored": {
        "driver_may_switch_stores": False,
        "repositions_when_idle": False,
    },
    "zone_based": {
        "driver_may_switch_stores": True,
        "repositions_when_idle": False,
    },
    "dynamic_repositioning": {
        "driver_may_switch_stores": True,
        "repositions_when_idle": True,
    },
}
DRIVER_STATES = (
    "available",
    "assigned",
    "waiting_for_order_readiness",
    "delivering",
    "returning",
    "repositioning",
    "off_shift",
)
AVAILABILITY_RULES = (
    "A driver cannot receive two simultaneous deliveries.",
    "A driver cannot be assigned while off shift.",
    "A driver must have a valid location.",
    "A driver must not be treated as available while delivering.",
    "Store and driver capacity constraints must be respected.",
)
COST_COMPONENTS = (
    "picker_wages",
    "packing_labor",
    "order_staging",
    "store_operating_overhead",
    "driver_wages",
    "paid_idle_time",
    "fuel",
    "vehicle_maintenance",
    "insurance",
    "vehicle_depreciation_or_leasing",
    "dispatch_technology",
    "administrative_overhead",
    "customer_support",
)
LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
DATASET_FIELDS = {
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
}


@dataclass(frozen=True)
class GeographyCodes:
    state_name: str
    state_fips: str
    county_name: str
    county_fips: str
    county_geoid: str
    code_list_url: str
    code_note: str


@dataclass(frozen=True)
class NeighborhoodSelection:
    method: str
    source_dataset_id: str
    name_field: str
    selected_names: tuple[str, ...]
    rationale: str


@dataclass(frozen=True)
class ConfirmedStore:
    osm_type: str
    osm_id: str
    source_title: str
    source_url: str
    date_accessed: str
    note: str


@dataclass(frozen=True)
class StoreCollectionConfig:
    osm_key: str
    osm_value: str
    duplicate_distance_meters: float
    overpass_url: str
    user_agent: str
    confirmed_stores: tuple[ConfirmedStore, ...]
    excluded_stores: tuple[ConfirmedStore, ...]
    unresolved_checks: tuple[ConfirmedStore, ...]


@dataclass(frozen=True)
class OutputPaths:
    raw_neighborhoods: str
    raw_overpass: str
    study_area: str
    stores_raw: str
    stores_cleaned: str
    stores_csv: str
    validation_report: str
    store_map: str

    def resolved(self, project_root: Path) -> dict[str, Path]:
        return {
            "raw_neighborhoods": resolve_inside(
                project_root, self.raw_neighborhoods, where="outputs.raw_neighborhoods"
            ),
            "raw_overpass": resolve_inside(
                project_root, self.raw_overpass, where="outputs.raw_overpass"
            ),
            "study_area": resolve_inside(
                project_root, self.study_area, where="outputs.study_area"
            ),
            "stores_raw": resolve_inside(
                project_root, self.stores_raw, where="outputs.stores_raw"
            ),
            "stores_cleaned": resolve_inside(
                project_root, self.stores_cleaned, where="outputs.stores_cleaned"
            ),
            "stores_csv": resolve_inside(
                project_root, self.stores_csv, where="outputs.stores_csv"
            ),
            "validation_report": resolve_inside(
                project_root, self.validation_report, where="outputs.validation_report"
            ),
            "store_map": resolve_inside(
                project_root, self.store_map, where="outputs.store_map"
            ),
        }


@dataclass(frozen=True)
class StudyAreaConfig:
    data_class: DataClass
    id: str
    label: str
    status: str
    place_context: str
    geography: GeographyCodes
    storage_crs: str
    analysis_crs: str
    analysis_crs_status: str
    analysis_crs_note: str
    boundary_relative_path: str | None
    boundary_path: Path | None
    selection: NeighborhoodSelection
    store_collection: StoreCollectionConfig
    outputs: OutputPaths


@dataclass(frozen=True)
class DatasetRecord:
    id: str
    dataset_name: str
    source_organization: str
    source_url: str | None
    date_accessed: str | None
    geographic_coverage: str
    data_year: str | None
    license_or_usage: str
    processing_performed: str
    known_limitations: str
    status: str
    data_class: DataClass
    intended_use: str


@dataclass(frozen=True)
class DataSourcesConfig:
    data_class: DataClass
    datasets: tuple[DatasetRecord, ...]

    def dataset(self, dataset_id: str) -> DatasetRecord:
        for item in self.datasets:
            if item.id == dataset_id:
                return item
        known = ", ".join(item.id for item in self.datasets)
        raise ConfigurationError(f"Unknown dataset '{dataset_id}'. Known: {known}")


@dataclass(frozen=True)
class HouseholdDemandSettings:
    count_column: str
    population_column: str
    size_table: str
    vehicle_table: str
    income_column: str
    demand_weight_rule: str
    income_band_breaks_usd: tuple[float, ...]
    placement_attempts: int
    minimum_building_area_m2: float


@dataclass(frozen=True)
class OrderDemandSettings:
    operating_day: str
    arrival_process: str
    timestamp_basis: str
    basket_distribution: str
    basket_cv: float
    item_distribution: str
    pick_base_minutes: float
    pick_minutes_per_item: float
    peak_hours: tuple[int, ...]
    priority_peak: str
    priority_standard: str


@dataclass(frozen=True)
class SeedOffsets:
    household_points: int
    orders_low: int
    orders_medium: int
    orders_high: int
    zones: int


@dataclass(frozen=True)
class DemandConfig:
    data_class: DataClass
    random_seed: int
    scenario_names: tuple[str, ...]
    hourly_arrival_weights: tuple[float, ...]
    mean_orders_per_scenario: tuple[tuple[str, float], ...]
    basket_value_usd: tuple[tuple[str, float], ...]
    item_count: tuple[tuple[str, float], ...]
    pick_time_minutes: tuple[tuple[str, float], ...]
    households: HouseholdDemandSettings
    orders: OrderDemandSettings
    seed_offsets: SeedOffsets
    output_paths: dict[str, str]
    note: str

    def resolved_outputs(self, project_root: Path) -> dict[str, Path]:
        return {
            name: resolve_inside(project_root, relative, where=f"demand.outputs.{name}")
            for name, relative in self.output_paths.items()
        }

    def scenario_value(self, field: str, scenario: str) -> float:
        mapping = {
            "mean_orders_per_scenario": self.mean_orders_per_scenario,
            "basket_value_usd": self.basket_value_usd,
            "item_count": self.item_count,
            "pick_time_minutes": self.pick_time_minutes,
        }
        if field not in mapping:
            raise ConfigurationError(f"Unknown demand field {field}")
        for name, value in mapping[field]:
            if name == scenario:
                return value
        raise ConfigurationError(f"Unknown demand scenario {scenario}")

    def order_seed_offset(self, scenario: str) -> int:
        offsets = {
            "low": self.seed_offsets.orders_low,
            "medium": self.seed_offsets.orders_medium,
            "high": self.seed_offsets.orders_high,
        }
        if scenario not in offsets:
            raise ConfigurationError(f"Unknown demand scenario {scenario}")
        return offsets[scenario]


@dataclass(frozen=True)
class StrategyConfig:
    id: str
    description: str
    driver_may_switch_stores: bool
    repositions_when_idle: bool


@dataclass(frozen=True)
class ZoneSettings:
    zone_count: int
    method: str
    zone_store_max_minutes: float
    kmeans_iterations: int


@dataclass(frozen=True)
class OperationsConfig:
    data_class: DataClass
    strategies: tuple[StrategyConfig, ...]
    driver_count: int
    shift_start_hour: int
    shift_end_hour: int
    driver_capacity_orders: int
    max_batch_orders: int
    availability_rules: tuple[str, ...]
    driver_states: tuple[str, ...]
    zones: ZoneSettings
    output_paths: dict[str, str]
    note: str

    def resolved_outputs(self, project_root: Path) -> dict[str, Path]:
        return {
            name: resolve_inside(project_root, relative, where=f"operations.outputs.{name}")
            for name, relative in self.output_paths.items()
        }


@dataclass(frozen=True)
class SimulationConfig:
    data_class: DataClass
    random_seed: int
    time_unit: str
    horizon_hours: float | None
    replications: int | None
    traffic_multiplier: float | None
    note: str


@dataclass(frozen=True)
class CostsConfig:
    data_class: DataClass
    currency: str
    sourcing_status: str
    components: tuple[tuple[str, float | None], ...]
    note: str

    def amount(self, name: str) -> float | None:
        for key, value in self.components:
            if key == name:
                return value
        known = ", ".join(key for key, _value in self.components)
        raise ConfigurationError(f"Unknown cost component '{name}'. Known: {known}")


@dataclass(frozen=True)
class LoggingConfig:
    level: str
    file_name: str
    console: bool


@dataclass(frozen=True)
class ProjectConfig:
    project_root: Path
    study_area: StudyAreaConfig
    data_sources: DataSourcesConfig
    demand: DemandConfig
    operations: OperationsConfig
    simulation: SimulationConfig
    costs: CostsConfig
    logging: LoggingConfig
    geography: "GeographyConfig"
    service: "ServiceConfig"
    dispatch: "DispatchConfig"


def load_yaml(path: Path) -> Any:
    """Read one YAML document. An empty file is an error, not an empty config."""
    if not path.is_file():
        raise ConfigurationError(f"Missing configuration file: {path}")
    try:
        with path.open("r", encoding="utf-8") as handle:
            loaded = yaml.safe_load(handle)
    except yaml.YAMLError as exc:
        raise ConfigurationError(f"Could not parse {path}: {exc}") from exc
    if loaded is None:
        raise ConfigurationError(f"Configuration file is empty: {path}")
    return loaded


def load_logging_config(project_root: Path) -> LoggingConfig:
    """Validate ``config/logging.yaml`` under an explicit project root."""
    root = _existing_root(project_root)
    return _parse_logging(load_yaml(root / "config" / LOGGING_FILE))


def load_project(project_root: Path | None = None) -> ProjectConfig:
    """Load every configuration file from the project root."""
    root = find_project_root() if project_root is None else _existing_root(project_root)
    config_dir = root / "config"
    study_area = _parse_study_area(load_yaml(config_dir / STUDY_AREA_FILE), root)
    sources = _parse_data_sources(load_yaml(config_dir / DATA_SOURCES_FILE))
    try:
        sources.dataset(study_area.selection.source_dataset_id)
    except ConfigurationError as exc:
        raise ConfigurationError(
            "selection.source_dataset_id must match a dataset in data_sources.yaml"
        ) from exc
    return ProjectConfig(
        project_root=root,
        study_area=study_area,
        data_sources=sources,
        demand=_parse_demand(load_yaml(config_dir / DEMAND_FILE), root),
        operations=_parse_operations(load_yaml(config_dir / OPERATIONS_FILE), root),
        simulation=_parse_simulation(load_yaml(config_dir / SIMULATION_FILE)),
        costs=_parse_costs(load_yaml(config_dir / COSTS_FILE)),
        logging=load_logging_config(root),
        geography=_load_geography(load_yaml(config_dir / "geography.yaml"), root),
        service=_load_service(load_yaml(config_dir / SERVICE_FILE), root),
        dispatch=_load_dispatch(load_yaml(config_dir / DISPATCH_FILE), root),
    )


def _load_geography(raw: object, project_root: Path) -> object:
    """Load Phase 2 settings. Imported lazily so the parser can reuse this module."""
    from utils.geography_config import parse_geography

    return parse_geography(raw, project_root)


def _load_service(raw: object, project_root: Path) -> object:
    """Load Phase 4 settings. Imported lazily so the parser can reuse this module."""
    from utils.service_config import parse_service

    return parse_service(raw, project_root)


def _load_dispatch(raw: object, project_root: Path) -> object:
    """Load Phase 6 settings. Imported lazily so the parser can reuse this module."""
    from utils.dispatch_config import parse_dispatch

    return parse_dispatch(raw, project_root)


def _existing_root(project_root: Path) -> Path:
    root = Path(project_root).resolve()
    if not (root / "config").is_dir():
        raise ProjectRootError(f"config/ is missing under {root}")
    return root


def _parse_study_area(raw: object, project_root: Path) -> StudyAreaConfig:
    data = _mapping(raw, "study_area.yaml")
    _exact_keys(
        data,
        {
            "data_class",
            "id",
            "label",
            "status",
            "place_context",
            "geography",
            "storage_crs",
            "analysis_crs",
            "analysis_crs_status",
            "analysis_crs_note",
            "boundary_relative_path",
            "selection",
            "store_collection",
            "outputs",
        },
        "study_area.yaml",
    )
    status = _choice(
        data["status"],
        {"boundary_not_defined", "boundary_defined"},
        "study_area.status",
    )
    relative = _optional_string(
        data["boundary_relative_path"], "boundary_relative_path"
    )
    if relative is None:
        if status != "boundary_not_defined":
            raise ConfigurationError(
                "status must be boundary_not_defined while boundary_relative_path is null"
            )
        boundary_path = None
    else:
        if status != "boundary_defined":
            raise ConfigurationError(
                "status must be boundary_defined when boundary_relative_path is set"
            )
        boundary_path = resolve_inside(
            project_root, relative, where="boundary_relative_path"
        )
    outputs = _parse_outputs(data["outputs"], project_root)
    if relative != outputs.study_area:
        raise ConfigurationError(
            "boundary_relative_path must match outputs.study_area"
        )
    storage_crs = _string(data["storage_crs"], "storage_crs")
    if storage_crs != "EPSG:4326":
        raise ConfigurationError("storage_crs must be EPSG:4326")
    return StudyAreaConfig(
        data_class=_data_class(
            data["data_class"], "study_area.yaml", expected=DataClass.ASSUMED_INPUT
        ),
        id=_slug(data["id"], "study_area.id"),
        label=_string(data["label"], "study_area.label"),
        status=status,
        place_context=_string(data["place_context"], "place_context"),
        geography=_parse_geography(data["geography"]),
        storage_crs=storage_crs,
        analysis_crs=_epsg(data["analysis_crs"], "analysis_crs"),
        analysis_crs_status=_choice(
            data["analysis_crs_status"],
            {"pending_phase1_verification", "verified"},
            "analysis_crs_status",
        ),
        analysis_crs_note=_string(data["analysis_crs_note"], "analysis_crs_note"),
        boundary_relative_path=relative,
        boundary_path=boundary_path,
        selection=_parse_selection(data["selection"]),
        store_collection=_parse_store_collection(data["store_collection"]),
        outputs=outputs,
    )


def _parse_selection(raw: object) -> NeighborhoodSelection:
    data = _mapping(raw, "selection")
    _exact_keys(
        data,
        {"method", "source_dataset_id", "name_field", "selected_names", "rationale"},
        "selection",
    )
    method = _string(data["method"], "selection.method")
    if method != "union_of_official_neighborhoods":
        raise ConfigurationError(
            "selection.method must be union_of_official_neighborhoods"
        )
    names = _string_tuple(data["selected_names"], "selection.selected_names")
    return NeighborhoodSelection(
        method=method,
        source_dataset_id=_slug(data["source_dataset_id"], "selection.source_dataset_id"),
        name_field=_string(data["name_field"], "selection.name_field"),
        selected_names=names,
        rationale=_string(data["rationale"], "selection.rationale"),
    )


def _parse_store_collection(raw: object) -> StoreCollectionConfig:
    data = _mapping(raw, "store_collection")
    _exact_keys(
        data,
        {
            "osm_key",
            "osm_value",
            "duplicate_distance_meters",
            "overpass_url",
            "user_agent",
            "confirmed_stores",
            "excluded_stores",
            "unresolved_checks",
        },
        "store_collection",
    )
    distance = _positive_number(
        data["duplicate_distance_meters"], "duplicate_distance_meters"
    )
    if distance > 500:
        raise ConfigurationError(
            "duplicate_distance_meters must be 500 or less so distant stores are not merged"
        )
    confirmations = _parse_store_evidence(data["confirmed_stores"], "confirmed_stores")
    exclusions = _parse_store_evidence(data["excluded_stores"], "excluded_stores")
    unresolved = _parse_store_evidence(data["unresolved_checks"], "unresolved_checks")
    identities = [
        (item.osm_type, item.osm_id)
        for item in (*confirmations, *exclusions, *unresolved)
    ]
    if len(set(identities)) != len(identities):
        raise ConfigurationError("A store can appear in only one retailer-evidence list")
    return StoreCollectionConfig(
        osm_key=_string(data["osm_key"], "store_collection.osm_key"),
        osm_value=_string(data["osm_value"], "store_collection.osm_value"),
        duplicate_distance_meters=distance,
        overpass_url=_https_url(data["overpass_url"], "store_collection.overpass_url"),
        user_agent=_string(data["user_agent"], "store_collection.user_agent"),
        confirmed_stores=confirmations,
        excluded_stores=exclusions,
        unresolved_checks=unresolved,
    )


def _parse_store_evidence(value: object, where: str) -> tuple[ConfirmedStore, ...]:
    if not isinstance(value, list):
        raise ConfigurationError(f"{where} must be a list")
    records = tuple(_parse_confirmation(item, index, where) for index, item in enumerate(value))
    keys = [(item.osm_type, item.osm_id) for item in records]
    if len(set(keys)) != len(keys):
        raise ConfigurationError(f"{where} osm identities must be unique")
    return records


def _parse_confirmation(raw: object, index: int, where_prefix: str = "confirmed_stores") -> ConfirmedStore:
    where = f"{where_prefix}[{index}]"
    data = _mapping(raw, where)
    _exact_keys(
        data,
        {"osm_type", "osm_id", "source_title", "source_url", "date_accessed", "note"},
        where,
    )
    return ConfirmedStore(
        osm_type=_choice(data["osm_type"], {"node", "way", "relation"}, f"{where}.osm_type"),
        osm_id=_osm_id(data["osm_id"], f"{where}.osm_id"),
        source_title=_string(data["source_title"], f"{where}.source_title"),
        source_url=_https_url(data["source_url"], f"{where}.source_url"),
        date_accessed=_iso_date(data["date_accessed"], f"{where}.date_accessed"),
        note=_string(data["note"], f"{where}.note"),
    )


def _parse_outputs(raw: object, project_root: Path) -> OutputPaths:
    data = _mapping(raw, "outputs")
    _exact_keys(
        data,
        {
            "raw_neighborhoods",
            "raw_overpass",
            "study_area",
            "stores_raw",
            "stores_cleaned",
            "stores_csv",
            "validation_report",
            "store_map",
        },
        "outputs",
    )
    paths = {
        key: _string(data[key], f"outputs.{key}")
        for key in (
            "raw_neighborhoods",
            "raw_overpass",
            "study_area",
            "stores_raw",
            "stores_cleaned",
            "stores_csv",
            "validation_report",
            "store_map",
        )
    }
    for key, relative in paths.items():
        resolve_inside(project_root, relative, where=f"outputs.{key}")
    return OutputPaths(**paths)


def _osm_id(value: object, where: str) -> str:
    if isinstance(value, bool):
        raise ConfigurationError(f"{where} must be an OSM id")
    if isinstance(value, int) and value > 0:
        return str(value)
    text = _string(value, where)
    if not text.isdigit() or text.startswith("0"):
        raise ConfigurationError(f"{where} must be a positive OSM id")
    return text


def _parse_geography(raw: object) -> GeographyCodes:
    data = _mapping(raw, "geography")
    _exact_keys(
        data,
        {
            "state_name",
            "state_fips",
            "county_name",
            "county_fips",
            "county_geoid",
            "code_list_url",
            "code_note",
        },
        "geography",
    )
    state_fips = _fips(data["state_fips"], "state_fips", width=2)
    county_fips = _fips(data["county_fips"], "county_fips", width=3)
    county_geoid = _fips(data["county_geoid"], "county_geoid", width=5)
    if state_fips + county_fips != county_geoid:
        raise ConfigurationError(
            "county_geoid must equal state_fips concatenated with county_fips"
        )
    return GeographyCodes(
        state_name=_string(data["state_name"], "state_name"),
        state_fips=state_fips,
        county_name=_string(data["county_name"], "county_name"),
        county_fips=county_fips,
        county_geoid=county_geoid,
        code_list_url=_https_url(data["code_list_url"], "code_list_url"),
        code_note=_string(data["code_note"], "geography.code_note"),
    )


def _parse_data_sources(raw: object) -> DataSourcesConfig:
    data = _mapping(raw, "data_sources.yaml")
    _exact_keys(data, {"data_class", "datasets"}, "data_sources.yaml")
    rows = data["datasets"]
    if not isinstance(rows, list) or not rows:
        raise ConfigurationError("datasets must be a non-empty list")
    datasets = tuple(_parse_dataset(item, index) for index, item in enumerate(rows))
    ids = [item.id for item in datasets]
    if len(set(ids)) != len(ids):
        raise ConfigurationError("dataset ids must be unique")
    return DataSourcesConfig(
        data_class=_data_class(
            data["data_class"], "data_sources.yaml", expected=DataClass.PUBLIC_SOURCE
        ),
        datasets=datasets,
    )


def _parse_dataset(raw: object, index: int) -> DatasetRecord:
    where = f"datasets[{index}]"
    data = _mapping(raw, where)
    _exact_keys(data, DATASET_FIELDS, where)
    status = _choice(
        data["status"],
        {"not_retrieved", "not_identified", "retrieved"},
        f"{where}.status",
    )
    source_url = _optional_https(data["source_url"], f"{where}.source_url")
    date_accessed = _optional_date(data["date_accessed"], f"{where}.date_accessed")
    data_year = _optional_string(data["data_year"], f"{where}.data_year")
    processing = _string(data["processing_performed"], f"{where}.processing_performed")
    if status == "not_identified":
        if source_url is not None or date_accessed is not None or data_year is not None:
            raise ConfigurationError(
                f"{where} is not_identified, so source_url, date_accessed, and data_year must be null"
            )
        if processing != "not_identified":
            raise ConfigurationError(
                f"{where}.processing_performed must be not_identified"
            )
    elif status == "not_retrieved":
        if source_url is None:
            raise ConfigurationError(f"{where}.source_url is required before retrieval")
        if date_accessed is not None or data_year is not None:
            raise ConfigurationError(
                f"{where} is not_retrieved, so date_accessed and data_year must be null"
            )
        if processing != "not_retrieved":
            raise ConfigurationError(
                f"{where}.processing_performed must be not_retrieved"
            )
    else:
        if source_url is None or date_accessed is None:
            raise ConfigurationError(
                f"{where} is retrieved, so source_url and date_accessed are required"
            )
        if processing in {"not_retrieved", "not_identified"}:
            raise ConfigurationError(
                f"{where}.processing_performed must describe the retrieval"
            )
    return DatasetRecord(
        id=_slug(data["id"], f"{where}.id"),
        dataset_name=_string(data["dataset_name"], f"{where}.dataset_name"),
        source_organization=_string(
            data["source_organization"], f"{where}.source_organization"
        ),
        source_url=source_url,
        date_accessed=date_accessed,
        geographic_coverage=_string(
            data["geographic_coverage"], f"{where}.geographic_coverage"
        ),
        data_year=data_year,
        license_or_usage=_string(data["license_or_usage"], f"{where}.license_or_usage"),
        processing_performed=processing,
        known_limitations=_string(
            data["known_limitations"], f"{where}.known_limitations"
        ),
        status=status,
        data_class=_data_class(
            data["data_class"], where, expected=DataClass.PUBLIC_SOURCE
        ),
        intended_use=_string(data["intended_use"], f"{where}.intended_use"),
    )


def _parse_demand(raw: object, project_root: Path) -> DemandConfig:
    data = _mapping(raw, "demand.yaml")
    _exact_keys(
        data,
        {
            "data_class",
            "random_seed",
            "scenario_names",
            "hourly_arrival_weights",
            "mean_orders_per_scenario",
            "basket_value_usd",
            "item_count",
            "pick_time_minutes",
            "households",
            "orders",
            "seed_offsets",
            "outputs",
            "note",
        },
        "demand.yaml",
    )
    names = _string_tuple(data["scenario_names"], "scenario_names")
    if names != SCENARIO_NAMES:
        raise ConfigurationError("scenario_names must be low, medium, high, in that order")
    weights = _require_set(
        _optional_hourly_weights(data["hourly_arrival_weights"], "hourly_arrival_weights"),
        "hourly_arrival_weights",
    )
    means = _require_set(
        _optional_scenario_map(data["mean_orders_per_scenario"], "mean_orders_per_scenario"),
        "mean_orders_per_scenario",
    )
    baskets = _require_set(
        _optional_scenario_map(data["basket_value_usd"], "basket_value_usd"),
        "basket_value_usd",
    )
    items = _require_set(
        _optional_scenario_map(data["item_count"], "item_count"),
        "item_count",
    )
    pick_times = _require_set(
        _optional_scenario_map(data["pick_time_minutes"], "pick_time_minutes"),
        "pick_time_minutes",
    )
    for name, value in items:
        if not float(value).is_integer():
            raise ConfigurationError(f"item_count.{name} must be a whole number")
    orders = _parse_order_settings(data["orders"])
    for name, value in items:
        expected = orders.pick_base_minutes + orders.pick_minutes_per_item * value
        actual = dict(pick_times)[name]
        if abs(expected - actual) > 1e-6:
            raise ConfigurationError(
                f"pick_time_minutes.{name} must equal pick_base_minutes + "
                "pick_minutes_per_item * item_count"
            )
    return DemandConfig(
        data_class=_data_class(
            data["data_class"], "demand.yaml", expected=DataClass.ASSUMED_INPUT
        ),
        random_seed=_nonnegative_int(data["random_seed"], "demand.random_seed"),
        scenario_names=names,
        hourly_arrival_weights=weights,
        mean_orders_per_scenario=means,
        basket_value_usd=baskets,
        item_count=items,
        pick_time_minutes=pick_times,
        households=_parse_household_settings(data["households"]),
        orders=orders,
        seed_offsets=_parse_seed_offsets(data["seed_offsets"]),
        output_paths=_named_outputs(
            data["outputs"],
            {
                "households_csv": "synthetic_households.csv",
                "households_geojson": "synthetic_households.geojson",
                "orders_csv": "synthetic_orders.csv",
                "demand_summary": "demand_summary.csv",
                "demand_map": "demand_distribution_map.html",
                "hourly_chart": "hourly_demand_chart.html",
            },
            project_root,
            "demand.outputs",
        ),
        note=_string(data["note"], "demand.note"),
    )


def _parse_operations(raw: object, project_root: Path) -> OperationsConfig:
    data = _mapping(raw, "operations.yaml")
    _exact_keys(
        data,
        {
            "data_class",
            "strategies",
            "driver_count",
            "shift_start_hour",
            "shift_end_hour",
            "driver_capacity_orders",
            "max_batch_orders",
            "availability_rules",
            "driver_states",
            "zones",
            "outputs",
            "note",
        },
        "operations.yaml",
    )
    strategies_raw = data["strategies"]
    if not isinstance(strategies_raw, list) or not strategies_raw:
        raise ConfigurationError("strategies must be a non-empty list")
    strategies = tuple(
        _parse_strategy(item, index) for index, item in enumerate(strategies_raw)
    )
    ids = tuple(item.id for item in strategies)
    if ids != STRATEGY_IDS:
        raise ConfigurationError(
            "strategies must be store_anchored, zone_based, and dynamic_repositioning, in that order"
        )
    rules = _string_tuple(data["availability_rules"], "availability_rules")
    if rules != AVAILABILITY_RULES:
        raise ConfigurationError("availability_rules do not match the required driver rules")
    states = _string_tuple(data["driver_states"], "driver_states")
    if states != DRIVER_STATES:
        raise ConfigurationError("driver_states do not match the required state set")
    start = _require_set(_optional_hour(data["shift_start_hour"], "shift_start_hour"), "shift_start_hour")
    end = _require_set(_optional_hour(data["shift_end_hour"], "shift_end_hour"), "shift_end_hour")
    if start >= end:
        raise ConfigurationError("shift_start_hour must be earlier than shift_end_hour")
    capacity = _require_set(
        _optional_positive_int(data["driver_capacity_orders"], "driver_capacity_orders"),
        "driver_capacity_orders",
    )
    if capacity != 1:
        raise ConfigurationError(
            "driver_capacity_orders must be 1. A driver cannot receive two simultaneous deliveries."
        )
    max_batch = _require_set(
        _optional_positive_int(data["max_batch_orders"], "max_batch_orders"),
        "max_batch_orders",
    )
    if max_batch > 3:
        raise ConfigurationError("max_batch_orders must be 1, 2, or 3")
    return OperationsConfig(
        data_class=_data_class(
            data["data_class"], "operations.yaml", expected=DataClass.ASSUMED_INPUT
        ),
        strategies=strategies,
        driver_count=_require_set(
            _optional_positive_int(data["driver_count"], "driver_count"),
            "driver_count",
        ),
        shift_start_hour=start,
        shift_end_hour=end,
        driver_capacity_orders=capacity,
        max_batch_orders=max_batch,
        availability_rules=rules,
        driver_states=states,
        zones=_parse_zones(data["zones"]),
        output_paths=_named_outputs(
            data["outputs"],
            {
                "delivery_zones": "delivery_zones.geojson",
                "zone_store_assignment": "zone_store_assignment.csv",
                "driver_config": "driver_config.yaml",
                "driver_strategy_config": "driver_strategy_config.yaml",
                "driver_checks": "driver_model_checks.csv",
            },
            project_root,
            "operations.outputs",
        ),
        note=_string(data["note"], "operations.note"),
    )


def _parse_household_settings(raw: object) -> HouseholdDemandSettings:
    data = _mapping(raw, "households")
    _exact_keys(
        data,
        {
            "count_column",
            "population_column",
            "size_table",
            "vehicle_table",
            "income_column",
            "demand_weight_rule",
            "income_band_breaks_usd",
            "placement_attempts",
            "minimum_building_area_m2",
        },
        "households",
    )
    if _string(data["count_column"], "households.count_column") != "B11001_E001":
        raise ConfigurationError("households.count_column must be B11001_E001")
    if _string(data["population_column"], "households.population_column") != "B01003_E001":
        raise ConfigurationError("households.population_column must be B01003_E001")
    if _string(data["size_table"], "households.size_table") != "B11016":
        raise ConfigurationError("households.size_table must be B11016")
    if _string(data["vehicle_table"], "households.vehicle_table") != "B25044":
        raise ConfigurationError("households.vehicle_table must be B25044")
    if _string(data["income_column"], "households.income_column") != "B19013_E001":
        raise ConfigurationError("households.income_column must be B19013_E001")
    if _string(data["demand_weight_rule"], "households.demand_weight_rule") != "uniform_one":
        raise ConfigurationError(
            "households.demand_weight_rule must be uniform_one. "
            "Income and vehicles are not used as a purchase model."
        )
    attempts = _require_set(
        _optional_positive_int(data["placement_attempts"], "households.placement_attempts"),
        "households.placement_attempts",
    )
    if attempts > 100:
        raise ConfigurationError("households.placement_attempts must be 100 or less")
    minimum_area = _positive_number(
        data["minimum_building_area_m2"], "households.minimum_building_area_m2"
    )
    if minimum_area > 50:
        raise ConfigurationError("households.minimum_building_area_m2 must be 50 or less")
    return HouseholdDemandSettings(
        count_column="B11001_E001",
        population_column="B01003_E001",
        size_table="B11016",
        vehicle_table="B25044",
        income_column="B19013_E001",
        demand_weight_rule="uniform_one",
        income_band_breaks_usd=_income_breaks(data["income_band_breaks_usd"]),
        placement_attempts=attempts,
        minimum_building_area_m2=minimum_area,
    )


def _parse_order_settings(raw: object) -> OrderDemandSettings:
    data = _mapping(raw, "orders")
    _exact_keys(
        data,
        {
            "operating_day",
            "arrival_process",
            "timestamp_basis",
            "basket_distribution",
            "basket_cv",
            "item_distribution",
            "pick_base_minutes",
            "pick_minutes_per_item",
            "peak_hours",
            "priority_peak",
            "priority_standard",
        },
        "orders",
    )
    arrival = _string(data["arrival_process"], "orders.arrival_process")
    if arrival != "poisson_per_household":
        raise ConfigurationError("orders.arrival_process must be poisson_per_household")
    if _string(data["timestamp_basis"], "orders.timestamp_basis") != "local_operating_day":
        raise ConfigurationError("orders.timestamp_basis must be local_operating_day")
    if _string(data["basket_distribution"], "orders.basket_distribution") != "lognormal":
        raise ConfigurationError("orders.basket_distribution must be lognormal")
    if _string(data["item_distribution"], "orders.item_distribution") != "poisson_minimum_one":
        raise ConfigurationError("orders.item_distribution must be poisson_minimum_one")
    coefficient = _positive_number(data["basket_cv"], "orders.basket_cv")
    if coefficient > 1:
        raise ConfigurationError("orders.basket_cv must be 1 or less")
    return OrderDemandSettings(
        operating_day=_iso_date(data["operating_day"], "orders.operating_day"),
        arrival_process=arrival,
        timestamp_basis="local_operating_day",
        basket_distribution="lognormal",
        basket_cv=coefficient,
        item_distribution="poisson_minimum_one",
        pick_base_minutes=_positive_number(data["pick_base_minutes"], "orders.pick_base_minutes"),
        pick_minutes_per_item=_positive_number(
            data["pick_minutes_per_item"], "orders.pick_minutes_per_item"
        ),
        peak_hours=_peak_hours(data["peak_hours"]),
        priority_peak=_string(data["priority_peak"], "orders.priority_peak"),
        priority_standard=_string(data["priority_standard"], "orders.priority_standard"),
    )


def _parse_seed_offsets(raw: object) -> SeedOffsets:
    data = _mapping(raw, "seed_offsets")
    _exact_keys(
        data,
        {"household_points", "orders_low", "orders_medium", "orders_high", "zones"},
        "seed_offsets",
    )
    values = {
        key: _nonnegative_int(data[key], f"seed_offsets.{key}")
        for key in ("household_points", "orders_low", "orders_medium", "orders_high", "zones")
    }
    if len(set(values.values())) != len(values):
        raise ConfigurationError("seed_offsets must be unique so each random stream stays separate")
    return SeedOffsets(**values)


def _parse_zones(raw: object) -> ZoneSettings:
    data = _mapping(raw, "zones")
    _exact_keys(
        data,
        {"zone_count", "method", "zone_store_max_minutes", "kmeans_iterations"},
        "zones",
    )
    if _string(data["method"], "zones.method") != "household_kmeans":
        raise ConfigurationError("zones.method must be household_kmeans")
    zone_count = _require_set(
        _optional_positive_int(data["zone_count"], "zones.zone_count"),
        "zones.zone_count",
    )
    if zone_count > 10:
        raise ConfigurationError("zones.zone_count must be 10 or less")
    iterations = _require_set(
        _optional_positive_int(data["kmeans_iterations"], "zones.kmeans_iterations"),
        "zones.kmeans_iterations",
    )
    if iterations > 200:
        raise ConfigurationError("zones.kmeans_iterations must be 200 or less")
    minutes = _positive_number(data["zone_store_max_minutes"], "zones.zone_store_max_minutes")
    if minutes > 60:
        raise ConfigurationError("zones.zone_store_max_minutes must be 60 or less")
    return ZoneSettings(
        zone_count=zone_count,
        method="household_kmeans",
        zone_store_max_minutes=minutes,
        kmeans_iterations=iterations,
    )


def _named_outputs(
    raw: object,
    expected: dict[str, str],
    project_root: Path,
    where: str,
) -> dict[str, str]:
    data = _mapping(raw, where)
    _exact_keys(data, set(expected), where)
    paths: dict[str, str] = {}
    for key, filename in expected.items():
        relative = _string(data[key], f"{where}.{key}")
        if Path(relative).name != filename:
            raise ConfigurationError(f"{where}.{key} must be named {filename}")
        resolve_inside(project_root, relative, where=f"{where}.{key}")
        paths[key] = relative
    return paths


def _require_set(value, where: str):
    if value is None:
        raise ConfigurationError(f"{where} must be set. Null is not zero.")
    return value


def _income_breaks(value: object) -> tuple[float, ...]:
    if not isinstance(value, list) or not value:
        raise ConfigurationError("households.income_band_breaks_usd must be a non-empty list")
    breaks = tuple(
        _positive_number(item, f"households.income_band_breaks_usd[{index}]")
        for index, item in enumerate(value)
    )
    if list(breaks) != sorted(breaks) or len(set(breaks)) != len(breaks):
        raise ConfigurationError("households.income_band_breaks_usd must be strictly increasing")
    if any(not float(item).is_integer() for item in breaks):
        raise ConfigurationError("households.income_band_breaks_usd must be whole dollars")
    return breaks


def _peak_hours(value: object) -> tuple[int, ...]:
    if not isinstance(value, list) or not value:
        raise ConfigurationError("orders.peak_hours must be a non-empty list")
    hours: list[int] = []
    for index, item in enumerate(value):
        if isinstance(item, bool) or not isinstance(item, int) or not 0 <= item <= 23:
            raise ConfigurationError(f"orders.peak_hours[{index}] must be an hour from 0 through 23")
        hours.append(item)
    if len(set(hours)) != len(hours):
        raise ConfigurationError("orders.peak_hours contains duplicates")
    return tuple(hours)


def _parse_strategy(raw: object, index: int) -> StrategyConfig:
    where = f"strategies[{index}]"
    data = _mapping(raw, where)
    _exact_keys(
        data,
        {
            "id",
            "description",
            "driver_may_switch_stores",
            "repositions_when_idle",
        },
        where,
    )
    strategy_id = _string(data["id"], f"{where}.id")
    if strategy_id not in STRATEGY_FLAGS:
        raise ConfigurationError(f"{where}.id is not one of the three delivery strategies")
    switches = _bool(data["driver_may_switch_stores"], f"{where}.driver_may_switch_stores")
    repositions = _bool(data["repositions_when_idle"], f"{where}.repositions_when_idle")
    expected = STRATEGY_FLAGS[strategy_id]
    if (
        switches != expected["driver_may_switch_stores"]
        or repositions != expected["repositions_when_idle"]
    ):
        raise ConfigurationError(f"{where} flags do not match the {strategy_id} strategy")
    return StrategyConfig(
        id=strategy_id,
        description=_string(data["description"], f"{where}.description"),
        driver_may_switch_stores=switches,
        repositions_when_idle=repositions,
    )


def _parse_simulation(raw: object) -> SimulationConfig:
    data = _mapping(raw, "simulation.yaml")
    _exact_keys(
        data,
        {
            "data_class",
            "random_seed",
            "time_unit",
            "horizon_hours",
            "replications",
            "traffic_multiplier",
            "note",
        },
        "simulation.yaml",
    )
    time_unit = _string(data["time_unit"], "time_unit")
    if time_unit != "minutes":
        raise ConfigurationError("time_unit must be minutes")
    return SimulationConfig(
        data_class=_data_class(
            data["data_class"], "simulation.yaml", expected=DataClass.ASSUMED_INPUT
        ),
        random_seed=_nonnegative_int(data["random_seed"], "simulation.random_seed"),
        time_unit=time_unit,
        horizon_hours=_optional_positive(data["horizon_hours"], "horizon_hours"),
        replications=_optional_positive_int(data["replications"], "replications"),
        traffic_multiplier=_optional_positive(
            data["traffic_multiplier"], "traffic_multiplier"
        ),
        note=_string(data["note"], "simulation.note"),
    )


def _parse_costs(raw: object) -> CostsConfig:
    data = _mapping(raw, "costs.yaml")
    _exact_keys(
        data,
        {"data_class", "currency", "sourcing_status", "components", "note"},
        "costs.yaml",
    )
    currency = _string(data["currency"], "currency")
    if currency != "USD":
        raise ConfigurationError("currency must be USD")
    status = _choice(
        data["sourcing_status"],
        {"not_sourced", "sourced"},
        "sourcing_status",
    )
    components_raw = _mapping(data["components"], "components")
    _exact_keys(components_raw, set(COST_COMPONENTS), "components")
    components = tuple(
        (name, _optional_nonnegative(components_raw[name], f"components.{name}"))
        for name in COST_COMPONENTS
    )
    sourced = [name for name, amount in components if amount is not None]
    if status == "not_sourced" and sourced:
        raise ConfigurationError(
            "sourcing_status is not_sourced, so every component amount must be null"
        )
    if status == "sourced" and not sourced:
        raise ConfigurationError(
            "sourcing_status is sourced, so at least one component amount must be set"
        )
    return CostsConfig(
        data_class=_data_class(
            data["data_class"], "costs.yaml", expected=DataClass.ASSUMED_INPUT
        ),
        currency=currency,
        sourcing_status=status,
        components=components,
        note=_string(data["note"], "costs.note"),
    )


def _parse_logging(raw: object) -> LoggingConfig:
    data = _mapping(raw, "logging.yaml")
    _exact_keys(data, {"version", "level", "file_name", "console"}, "logging.yaml")
    if data["version"] != 1:
        raise ConfigurationError("logging.yaml version must be 1")
    file_name = _string(data["file_name"], "file_name")
    if Path(file_name).name != file_name or not file_name.endswith(".log"):
        raise ConfigurationError("file_name must be a single .log file name")
    return LoggingConfig(
        level=_choice(data["level"], set(LOG_LEVELS), "logging.level"),
        file_name=file_name,
        console=_bool(data["console"], "logging.console"),
    )


def _mapping(value: object, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ConfigurationError(f"{where} must be a mapping")
    return value


def _exact_keys(mapping: dict[str, Any], allowed: set[str], where: str) -> None:
    missing = sorted(allowed - mapping.keys())
    unexpected = sorted(mapping.keys() - allowed)
    if missing or unexpected:
        raise ConfigurationError(f"{where} has missing={missing} unexpected={unexpected}")


def _string(value: object, where: str) -> str:
    if not isinstance(value, str) or value.strip() == "":
        raise ConfigurationError(f"{where} must be a non-empty string")
    return value


def _optional_string(value: object, where: str) -> str | None:
    if value is None:
        return None
    return _string(value, where)


def _string_tuple(value: object, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise ConfigurationError(f"{where} must be a non-empty list")
    items = tuple(_string(item, f"{where} item") for item in value)
    if len(set(items)) != len(items):
        raise ConfigurationError(f"{where} contains duplicates")
    return items


def _bool(value: object, where: str) -> bool:
    if not isinstance(value, bool):
        raise ConfigurationError(f"{where} must be true or false")
    return value


def _choice(value: object, allowed: set[str], where: str) -> str:
    text = _string(value, where)
    if text not in allowed:
        options = ", ".join(sorted(allowed))
        raise ConfigurationError(f"{where} must be one of: {options}")
    return text


def _slug(value: object, where: str) -> str:
    text = _string(value, where)
    if text != text.lower() or not text.replace("_", "").isalnum() or text.startswith("_"):
        raise ConfigurationError(f"{where} must be a lowercase slug")
    return text


def _data_class(value: object, where: str, *, expected: DataClass) -> DataClass:
    try:
        parsed = DataClass.parse(value, where=where)
    except ValueError as exc:
        raise ConfigurationError(str(exc)) from exc
    if parsed is not expected:
        raise ConfigurationError(
            f"{where} data_class must be {expected.value}, found {parsed.value}"
        )
    return parsed


def _fips(value: object, where: str, *, width: int) -> str:
    text = _string(value, where)
    if len(text) != width or not text.isdigit():
        raise ConfigurationError(f"{where} must be a {width}-digit FIPS string")
    return text


def _epsg(value: object, where: str) -> str:
    text = _string(value, where)
    prefix = "EPSG:"
    if not text.startswith(prefix) or not text[len(prefix) :].isdigit():
        raise ConfigurationError(f"{where} must be an EPSG code such as EPSG:32616")
    return text


def _https_url(value: object, where: str) -> str:
    text = _string(value, where)
    if not text.startswith("https://"):
        raise ConfigurationError(f"{where} must be an https URL")
    return text


def _optional_https(value: object, where: str) -> str | None:
    if value is None:
        return None
    return _https_url(value, where)


def _optional_date(value: object, where: str) -> str | None:
    if value is None:
        return None
    return _iso_date(value, where)


def _iso_date(value: object, where: str) -> str:
    text = _string(value, where)
    if len(text) != 10 or text[4] != "-" or text[7] != "-":
        raise ConfigurationError(f"{where} must be YYYY-MM-DD")
    year, month, day = text.split("-")
    if not (year.isdigit() and month.isdigit() and day.isdigit()):
        raise ConfigurationError(f"{where} must be YYYY-MM-DD")
    if not 1 <= int(month) <= 12 or not 1 <= int(day) <= 31:
        raise ConfigurationError(f"{where} is not a calendar date")
    return text


def _nonnegative_int(value: object, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ConfigurationError(f"{where} must be a non-negative integer")
    return value


def _optional_positive_int(value: object, where: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ConfigurationError(f"{where} must be a positive integer or null")
    return value


def _optional_hour(value: object, where: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 24:
        raise ConfigurationError(f"{where} must be an hour from 0 through 24, or null")
    return value


def _positive_number(value: object, where: str) -> float:
    number = _number(value, where)
    if number <= 0:
        raise ConfigurationError(f"{where} must be positive")
    return number


def _optional_positive(value: object, where: str) -> float | None:
    if value is None:
        return None
    return _positive_number(value, where)


def _optional_nonnegative(value: object, where: str) -> float | None:
    if value is None:
        return None
    number = _number(value, where)
    if number < 0:
        raise ConfigurationError(f"{where} must be zero or positive")
    return number


def _number(value: object, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigurationError(f"{where} must be a number")
    return float(value)


def _optional_hourly_weights(value: object, where: str) -> tuple[float, ...] | None:
    if value is None:
        return None
    if not isinstance(value, list) or len(value) != 24:
        raise ConfigurationError(f"{where} must be null or a list of 24 numbers")
    weights = tuple(_number(item, f"{where}[{index}]") for index, item in enumerate(value))
    if any(item < 0 for item in weights) or sum(weights) <= 0:
        raise ConfigurationError(f"{where} must be non-negative and not all zero")
    return weights


def _optional_scenario_map(
    value: object, where: str
) -> tuple[tuple[str, float], ...] | None:
    if value is None:
        return None
    data = _mapping(value, where)
    _exact_keys(data, set(SCENARIO_NAMES), where)
    return tuple((name, _positive_number(data[name], f"{where}.{name}")) for name in SCENARIO_NAMES)
