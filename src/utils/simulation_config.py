"""Phase 7 discrete-event simulation settings."""

from dataclasses import dataclass
from pathlib import Path

from utils.config import (
    SCENARIO_NAMES,
    _exact_keys,
    _mapping,
    _nonnegative_int,
    _number,
    _optional_positive,
    _positive_number,
    _string,
)
from utils.data_classes import DataClass
from utils.exceptions import ConfigurationError
from utils.paths import resolve_inside

OUTPUT_NAMES = {
    "simulation_events": "simulation_events.csv",
    "simulation_summary": "simulation_summary.csv",
    "driver_utilization": "driver_utilization.csv",
    "store_workload": "store_workload.csv",
    "strategy_performance": "strategy_performance.csv",
}
DISPATCH_METHODS = {"milp_batch", "milp_single", "greedy_single"}
REPLICATION_POLICIES = {"redraw_orders", "fixed_orders"}


@dataclass(frozen=True)
class StoreOperations:
    pickers_per_store: int
    picker_start_hour: int
    picker_end_hour: int
    pick_time_cv: float
    pack_minutes_mean: float
    pack_minutes_cv: float
    staging_slots_per_store: int


@dataclass(frozen=True)
class SimulationConfig:
    data_class: DataClass
    random_seed: int
    time_unit: str
    start_hour: float
    horizon_hours: float
    replications: int
    traffic_multiplier: float | None
    scenarios: tuple[str, ...]
    dispatch_method: str
    store_operations: StoreOperations
    replication_policy: str
    replication_orders_offset: int
    replication_durations_offset: int
    event_log_replications: int
    note: str
    output_paths: dict[str, str]

    @property
    def start_minute(self) -> float:
        return self.start_hour * 60.0

    @property
    def end_minute(self) -> float:
        return (self.start_hour + self.horizon_hours) * 60.0

    def resolved_outputs(self, project_root: Path) -> dict[str, Path]:
        return {
            name: resolve_inside(project_root, relative, where=f"simulation.outputs.{name}")
            for name, relative in self.output_paths.items()
        }


def parse_simulation(raw: object, project_root: Path) -> SimulationConfig:
    """Validate ``config/simulation.yaml``."""
    data = _mapping(raw, "simulation.yaml")
    _exact_keys(
        data,
        {
            "data_class",
            "random_seed",
            "time_unit",
            "start_hour",
            "horizon_hours",
            "replications",
            "traffic_multiplier",
            "scenarios",
            "dispatch_method",
            "store_operations",
            "replication_policy",
            "seed_offsets",
            "event_log_replications",
            "outputs",
            "note",
        },
        "simulation.yaml",
    )
    try:
        data_class = DataClass.parse(data["data_class"], where="simulation.yaml")
    except ValueError as exc:
        raise ConfigurationError(str(exc)) from exc
    if data_class is not DataClass.ASSUMED_INPUT:
        raise ConfigurationError("simulation.yaml data_class must be assumed_input")
    if _string(data["time_unit"], "time_unit") != "minutes":
        raise ConfigurationError("time_unit must be minutes")
    start = _number(data["start_hour"], "simulation.start_hour")
    horizon = _positive_number(data["horizon_hours"], "simulation.horizon_hours")
    if not 0 <= start < 24 or start + horizon > 24:
        raise ConfigurationError("the simulation period must lie inside the 24-hour operating day")
    replications = _nonnegative_int(data["replications"], "simulation.replications")
    if not 1 <= replications <= 100:
        raise ConfigurationError("simulation.replications must be from 1 through 100")
    method = _string(data["dispatch_method"], "simulation.dispatch_method")
    if method not in DISPATCH_METHODS:
        raise ConfigurationError(f"simulation.dispatch_method must be one of {sorted(DISPATCH_METHODS)}")
    policy = _string(data["replication_policy"], "simulation.replication_policy")
    if policy not in REPLICATION_POLICIES:
        raise ConfigurationError(f"simulation.replication_policy must be one of {sorted(REPLICATION_POLICIES)}")
    offsets = _mapping(data["seed_offsets"], "simulation.seed_offsets")
    _exact_keys(offsets, {"replication_orders", "replication_durations"}, "simulation.seed_offsets")
    orders_offset = _nonnegative_int(offsets["replication_orders"], "seed_offsets.replication_orders")
    durations_offset = _nonnegative_int(offsets["replication_durations"], "seed_offsets.replication_durations")
    if abs(orders_offset - durations_offset) < 100 * replications:
        raise ConfigurationError("simulation seed offsets must leave room for every replication stream")
    event_reps = _nonnegative_int(data["event_log_replications"], "simulation.event_log_replications")
    if not 1 <= event_reps <= replications:
        raise ConfigurationError("simulation.event_log_replications must be from 1 through replications")
    return SimulationConfig(
        data_class=data_class,
        random_seed=_nonnegative_int(data["random_seed"], "simulation.random_seed"),
        time_unit="minutes",
        start_hour=start,
        horizon_hours=horizon,
        replications=replications,
        traffic_multiplier=_optional_positive(data["traffic_multiplier"], "traffic_multiplier"),
        scenarios=_scenarios(data["scenarios"]),
        dispatch_method=method,
        store_operations=_store_operations(data["store_operations"]),
        replication_policy=policy,
        replication_orders_offset=orders_offset,
        replication_durations_offset=durations_offset,
        event_log_replications=event_reps,
        note=_string(data["note"], "simulation.note"),
        output_paths=_output_paths(data["outputs"], project_root),
    )


def _scenarios(value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise ConfigurationError("simulation.scenarios must be a non-empty list")
    items = tuple(_string(item, "simulation.scenarios item") for item in value)
    if len(set(items)) != len(items) or any(item not in SCENARIO_NAMES for item in items):
        raise ConfigurationError("simulation.scenarios must be distinct names from low, medium, high")
    return tuple(name for name in SCENARIO_NAMES if name in items)


def _store_operations(raw: object) -> StoreOperations:
    data = _mapping(raw, "simulation.store_operations")
    _exact_keys(
        data,
        {
            "pickers_per_store",
            "picker_start_hour",
            "picker_end_hour",
            "pick_time_cv",
            "pack_minutes_mean",
            "pack_minutes_cv",
            "staging_slots_per_store",
        },
        "simulation.store_operations",
    )
    pickers = _nonnegative_int(data["pickers_per_store"], "store_operations.pickers_per_store")
    if not 1 <= pickers <= 20:
        raise ConfigurationError("store_operations.pickers_per_store must be from 1 through 20")
    start = _nonnegative_int(data["picker_start_hour"], "store_operations.picker_start_hour")
    end = _nonnegative_int(data["picker_end_hour"], "store_operations.picker_end_hour")
    if not 0 <= start < end <= 24:
        raise ConfigurationError("store_operations picker hours must satisfy 0 <= start < end <= 24")
    slots = _nonnegative_int(data["staging_slots_per_store"], "store_operations.staging_slots_per_store")
    if not 1 <= slots <= 200:
        raise ConfigurationError("store_operations.staging_slots_per_store must be from 1 through 200")
    pick_cv = _number(data["pick_time_cv"], "store_operations.pick_time_cv")
    pack_cv = _number(data["pack_minutes_cv"], "store_operations.pack_minutes_cv")
    if not 0 <= pick_cv <= 2 or not 0 <= pack_cv <= 2:
        raise ConfigurationError("store_operations coefficients of variation must be from 0 through 2")
    pack_mean = _positive_number(data["pack_minutes_mean"], "store_operations.pack_minutes_mean")
    if pack_mean > 60:
        raise ConfigurationError("store_operations.pack_minutes_mean must be at most 60")
    return StoreOperations(
        pickers_per_store=pickers,
        picker_start_hour=start,
        picker_end_hour=end,
        pick_time_cv=pick_cv,
        pack_minutes_mean=pack_mean,
        pack_minutes_cv=pack_cv,
        staging_slots_per_store=slots,
    )


def _output_paths(raw: object, project_root: Path) -> dict[str, str]:
    data = _mapping(raw, "simulation.outputs")
    _exact_keys(data, set(OUTPUT_NAMES) | {"charts_dir"}, "simulation.outputs")
    paths: dict[str, str] = {}
    for key, filename in OUTPUT_NAMES.items():
        relative = _string(data[key], f"simulation.outputs.{key}")
        if Path(relative).name != filename:
            raise ConfigurationError(f"simulation.outputs.{key} must be named {filename}")
        resolve_inside(project_root, relative, where=f"simulation.outputs.{key}")
        paths[key] = relative
    charts = _string(data["charts_dir"], "simulation.outputs.charts_dir")
    resolve_inside(project_root, charts, where="simulation.outputs.charts_dir")
    paths["charts_dir"] = charts
    return paths
