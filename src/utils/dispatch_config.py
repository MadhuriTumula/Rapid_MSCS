"""Phase 6 dispatch, routing, and batching settings."""

from dataclasses import dataclass
from pathlib import Path

from utils.config import (
    SCENARIO_NAMES,
    _exact_keys,
    _mapping,
    _nonnegative_int,
    _number,
    _positive_number,
    _string,
)
from utils.data_classes import DataClass
from utils.exceptions import ConfigurationError
from utils.paths import resolve_inside

OUTPUT_NAMES = {
    "dispatch_results": "dispatch_results.csv",
    "driver_assignments": "driver_assignments.csv",
    "delivery_routes": "delivery_routes.csv",
    "batching_results": "batching_results.csv",
    "dispatch_comparison": "dispatch_comparison.csv",
    "solver_log": "dispatch_solver_log.csv",
    "dispatch_map": "dispatch_map.html",
}
SOLVER_NAMES = {"scipy_milp_highs"}


@dataclass(frozen=True)
class ObjectiveWeights:
    lateness_weight: float
    unserved_penalty_minutes: float
    urgency_window_minutes: float
    store_workload_weight_minutes: float
    workload_balance_weight_minutes_per_busy_hour: float
    reposition_weight: float


@dataclass(frozen=True)
class RepositioningSettings:
    horizon_minutes: float
    max_minutes: float


@dataclass(frozen=True)
class SolverSettings:
    name: str
    time_limit_seconds: float
    mip_rel_gap: float


@dataclass(frozen=True)
class DispatchConfig:
    data_class: DataClass
    scenarios: tuple[str, ...]
    epoch_minutes: float
    delivery_target_minutes: float
    max_lateness_minutes: float
    dispatch_lookahead_minutes: float
    batch_ready_window_minutes: float
    batch_candidate_limit: int
    objective: ObjectiveWeights
    repositioning: RepositioningSettings
    solver: SolverSettings
    map_scenario: str
    note: str
    output_paths: dict[str, str]

    def resolved_outputs(self, project_root: Path) -> dict[str, Path]:
        return {
            name: resolve_inside(project_root, relative, where=f"dispatch.outputs.{name}")
            for name, relative in self.output_paths.items()
        }


def parse_dispatch(raw: object, project_root: Path) -> DispatchConfig:
    """Validate ``config/dispatch.yaml``."""
    data = _mapping(raw, "dispatch.yaml")
    _exact_keys(
        data,
        {
            "data_class",
            "scenarios",
            "epoch_minutes",
            "delivery_target_minutes",
            "max_lateness_minutes",
            "dispatch_lookahead_minutes",
            "batch_ready_window_minutes",
            "batch_candidate_limit",
            "objective",
            "repositioning",
            "solver",
            "map_scenario",
            "note",
            "outputs",
        },
        "dispatch.yaml",
    )
    try:
        data_class = DataClass.parse(data["data_class"], where="dispatch.yaml")
    except ValueError as exc:
        raise ConfigurationError(str(exc)) from exc
    if data_class is not DataClass.ASSUMED_INPUT:
        raise ConfigurationError("dispatch.yaml data_class must be assumed_input")
    scenarios = _scenarios(data["scenarios"])
    epoch = _bounded(data["epoch_minutes"], "epoch_minutes", 0.5, 15)
    target = _bounded(data["delivery_target_minutes"], "delivery_target_minutes", 10, 240)
    lateness = _bounded(data["max_lateness_minutes"], "max_lateness_minutes", 0, 240, allow_zero=True)
    lookahead = _bounded(data["dispatch_lookahead_minutes"], "dispatch_lookahead_minutes", 0, 30, allow_zero=True)
    window = _bounded(data["batch_ready_window_minutes"], "batch_ready_window_minutes", 0, 60, allow_zero=True)
    limit = _nonnegative_int(data["batch_candidate_limit"], "batch_candidate_limit")
    if not 3 <= limit <= 20:
        raise ConfigurationError("batch_candidate_limit must be from 3 through 20")
    map_scenario = _string(data["map_scenario"], "map_scenario")
    if map_scenario not in scenarios:
        raise ConfigurationError("map_scenario must be one of the dispatch scenarios")
    return DispatchConfig(
        data_class=data_class,
        scenarios=scenarios,
        epoch_minutes=epoch,
        delivery_target_minutes=target,
        max_lateness_minutes=lateness,
        dispatch_lookahead_minutes=lookahead,
        batch_ready_window_minutes=window,
        batch_candidate_limit=limit,
        objective=_objective(data["objective"]),
        repositioning=_repositioning(data["repositioning"]),
        solver=_solver(data["solver"]),
        map_scenario=map_scenario,
        note=_string(data["note"], "dispatch.note"),
        output_paths=_output_paths(data["outputs"], project_root),
    )


def _scenarios(value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise ConfigurationError("dispatch.scenarios must be a non-empty list")
    items = tuple(_string(item, "dispatch.scenarios item") for item in value)
    if len(set(items)) != len(items) or any(item not in SCENARIO_NAMES for item in items):
        raise ConfigurationError("dispatch.scenarios must be distinct names from low, medium, high")
    return tuple(name for name in SCENARIO_NAMES if name in items)


def _objective(raw: object) -> ObjectiveWeights:
    data = _mapping(raw, "dispatch.objective")
    _exact_keys(
        data,
        {
            "lateness_weight",
            "unserved_penalty_minutes",
            "urgency_window_minutes",
            "store_workload_weight_minutes",
            "workload_balance_weight_minutes_per_busy_hour",
            "reposition_weight",
        },
        "dispatch.objective",
    )
    weights = ObjectiveWeights(
        lateness_weight=_bounded(data["lateness_weight"], "lateness_weight", 0, 20, allow_zero=True),
        unserved_penalty_minutes=_bounded(data["unserved_penalty_minutes"], "unserved_penalty_minutes", 1, 2000),
        urgency_window_minutes=_bounded(
            data["urgency_window_minutes"], "urgency_window_minutes", 0, 120, allow_zero=True
        ),
        store_workload_weight_minutes=_bounded(
            data["store_workload_weight_minutes"], "store_workload_weight_minutes", 0, 60, allow_zero=True
        ),
        workload_balance_weight_minutes_per_busy_hour=_bounded(
            data["workload_balance_weight_minutes_per_busy_hour"],
            "workload_balance_weight_minutes_per_busy_hour",
            0,
            60,
            allow_zero=True,
        ),
        reposition_weight=_bounded(data["reposition_weight"], "reposition_weight", 0, 20, allow_zero=True),
    )
    return weights


def _repositioning(raw: object) -> RepositioningSettings:
    data = _mapping(raw, "dispatch.repositioning")
    _exact_keys(data, {"horizon_minutes", "max_minutes"}, "dispatch.repositioning")
    return RepositioningSettings(
        horizon_minutes=_bounded(data["horizon_minutes"], "repositioning.horizon_minutes", 5, 180),
        max_minutes=_bounded(data["max_minutes"], "repositioning.max_minutes", 1, 60),
    )


def _solver(raw: object) -> SolverSettings:
    data = _mapping(raw, "dispatch.solver")
    _exact_keys(data, {"name", "time_limit_seconds", "mip_rel_gap"}, "dispatch.solver")
    name = _string(data["name"], "solver.name")
    if name not in SOLVER_NAMES:
        raise ConfigurationError("solver.name must be scipy_milp_highs")
    return SolverSettings(
        name=name,
        time_limit_seconds=_bounded(data["time_limit_seconds"], "solver.time_limit_seconds", 0.1, 600),
        mip_rel_gap=_bounded(data["mip_rel_gap"], "solver.mip_rel_gap", 0, 0.1, allow_zero=True),
    )


def _bounded(value: object, where: str, low: float, high: float, allow_zero: bool = False) -> float:
    number = _number(value, f"dispatch.{where}") if allow_zero else _positive_number(value, f"dispatch.{where}")
    if not low <= number <= high:
        raise ConfigurationError(f"dispatch.{where} must be from {low} through {high}")
    return number


def _output_paths(raw: object, project_root: Path) -> dict[str, str]:
    data = _mapping(raw, "dispatch.outputs")
    _exact_keys(data, set(OUTPUT_NAMES), "dispatch.outputs")
    paths: dict[str, str] = {}
    for key, filename in OUTPUT_NAMES.items():
        relative = _string(data[key], f"dispatch.outputs.{key}")
        if Path(relative).name != filename:
            raise ConfigurationError(f"dispatch.outputs.{key} must be named {filename}")
        resolve_inside(project_root, relative, where=f"dispatch.outputs.{key}")
        paths[key] = relative
    return paths
