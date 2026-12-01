"""Phase 10 experiment settings.

Every factor has a low, a medium, and a high level. One of them is the
baseline already used by Phases 7 and 8. A cost baseline must equal the
sourced or configured value. Two replications are the minimum.
"""

from dataclasses import dataclass
from pathlib import Path

from utils.config import _exact_keys, _mapping, _nonnegative_int, _number, _string
from utils.data_classes import DataClass
from utils.exceptions import ConfigurationError
from utils.paths import resolve_inside

FACTORS = (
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
)
LEVELS = ("low", "medium", "high")
METHODS = {"simulated", "repriced", "coverage"}
HOURLY_PROFILES = {"flat", "baseline", "evening_peak"}
OUTPUT_NAMES = {
    "sensitivity_results": "sensitivity_results.csv",
    "optimization_results": "optimization_results.csv",
    "sensitivity_charts": "sensitivity_charts.html",
    "experiment_summary": "experiment_summary.md",
}


@dataclass(frozen=True)
class Factor:
    name: str
    unit: str
    baseline_level: str
    method: str
    levels: dict[str, float | str]
    note: str

    @property
    def baseline_value(self):
        return self.levels[self.baseline_level]


@dataclass(frozen=True)
class OptimizationPlan:
    pickers_per_store: tuple[int, ...]
    driver_count: tuple[int, ...]
    sla_share_rule: float
    note: str


@dataclass(frozen=True)
class ExperimentsConfig:
    data_class: DataClass
    scenario: str
    replications: int
    random_seed: int
    order_offset: int
    duration_offset: int
    optimization_order_offset: int
    optimization_duration_offset: int
    factors: dict[str, Factor]
    optimization: OptimizationPlan
    output_paths: dict[str, str]
    note: str

    def resolved_outputs(self, project_root: Path) -> dict[str, Path]:
        return {
            name: resolve_inside(project_root, relative, where=f"experiments.outputs.{name}")
            for name, relative in self.output_paths.items()
        }


def parse_experiments(raw: object, project_root: Path, config) -> ExperimentsConfig:
    """Validate ``config/experiments.yaml`` against the operating configuration."""
    data = _mapping(raw, "experiments.yaml")
    _exact_keys(
        data,
        {
            "data_class",
            "scenario",
            "replications",
            "minimum_replications",
            "random_seed",
            "seed_offsets",
            "outputs",
            "factors",
            "optimization",
            "note",
        },
        "experiments.yaml",
    )
    try:
        data_class = DataClass.parse(data["data_class"], where="experiments.yaml")
    except ValueError as exc:
        raise ConfigurationError(str(exc)) from exc
    if data_class is not DataClass.ASSUMED_INPUT:
        raise ConfigurationError("experiments.yaml data_class must be assumed_input")
    scenario = _string(data["scenario"], "experiments.scenario")
    if scenario not in {"low", "medium", "high"}:
        raise ConfigurationError("experiments.scenario must be low, medium, or high")
    minimum = _nonnegative_int(data["minimum_replications"], "experiments.minimum_replications")
    replications = _nonnegative_int(data["replications"], "experiments.replications")
    if minimum < 2:
        raise ConfigurationError("experiments.minimum_replications must be at least 2")
    if not minimum <= replications <= 30:
        raise ConfigurationError("experiments.replications must be from the minimum through 30")
    offsets = _mapping(data["seed_offsets"], "experiments.seed_offsets")
    _exact_keys(offsets, {"orders", "durations", "optimization_orders", "optimization_durations"}, "experiments.seed_offsets")
    order_offset = _nonnegative_int(offsets["orders"], "seed_offsets.orders")
    duration_offset = _nonnegative_int(offsets["durations"], "seed_offsets.durations")
    opt_orders = _nonnegative_int(offsets["optimization_orders"], "seed_offsets.optimization_orders")
    opt_durations = _nonnegative_int(offsets["optimization_durations"], "seed_offsets.optimization_durations")
    if min(abs(order_offset - duration_offset), abs(opt_orders - opt_durations), abs(order_offset - opt_orders)) < 100:
        raise ConfigurationError("experiment seed offsets must stay at least 100 apart")
    factors = _factors(data["factors"], config)
    return ExperimentsConfig(
        data_class=data_class,
        scenario=scenario,
        replications=replications,
        random_seed=_nonnegative_int(data["random_seed"], "experiments.random_seed"),
        order_offset=order_offset,
        duration_offset=duration_offset,
        optimization_order_offset=opt_orders,
        optimization_duration_offset=opt_durations,
        factors=factors,
        optimization=_optimization(data["optimization"], factors),
        output_paths=_paths(data["outputs"], project_root),
        note=_string(data["note"], "experiments.note"),
    )


def _factors(raw: object, config) -> dict[str, Factor]:
    data = _mapping(raw, "experiments.factors")
    _exact_keys(data, set(FACTORS), "experiments.factors")
    factors = {}
    for name in FACTORS:
        entry = _mapping(data[name], f"experiments.factors.{name}")
        _exact_keys(entry, {"unit", "baseline_level", "method", "note", "levels"}, f"experiments.factors.{name}")
        method = _string(entry["method"], f"{name}.method")
        if method not in METHODS:
            raise ConfigurationError(f"{name}.method must be one of {sorted(METHODS)}")
        baseline = _string(entry["baseline_level"], f"{name}.baseline_level")
        if baseline not in LEVELS:
            raise ConfigurationError(f"{name}.baseline_level must be low, medium, or high")
        levels = _levels(entry["levels"], name)
        factor = Factor(name, _string(entry["unit"], f"{name}.unit"), baseline, method, levels, _string(entry["note"], f"{name}.note"))
        _check_baseline(factor, config)
        factors[name] = factor
    return factors


def _levels(raw: object, name: str) -> dict[str, float | str]:
    data = _mapping(raw, f"{name}.levels")
    _exact_keys(data, set(LEVELS), f"{name}.levels")
    levels: dict[str, float | str] = {}
    for level in LEVELS:
        value = data[level]
        if isinstance(value, str):
            levels[level] = _string(value, f"{name}.levels.{level}")
        else:
            levels[level] = _number(value, f"{name}.levels.{level}")
        if levels[level] == "" or (isinstance(levels[level], float) and levels[level] < 0):
            raise ConfigurationError(f"{name}.levels.{level} must be set")
    if len(set(map(str, levels.values()))) < 2:
        raise ConfigurationError(f"{name} needs at least two distinct values")
    return levels


def _check_baseline(factor: Factor, config) -> None:
    value = factor.baseline_value
    expected = {
        "daily_order_volume": config.demand.scenario_value("mean_orders_per_scenario", "medium"),
        "hourly_demand_distribution": "baseline",
        "number_of_drivers": config.operations.driver_count,
        "driver_wages": config.costs.value("driver_hourly_wage_usd"),
        "picker_wages": config.costs.value("picker_hourly_wage_usd"),
        "fuel_prices": config.costs.value("gasoline_usd_per_gallon"),
        "picking_capacity": config.simulation.store_operations.pickers_per_store,
        "picking_time": 1.0,
        "travel_time_thresholds": config.service.assignment_threshold_minutes,
        "traffic_multiplier": 1.0,
        "batch_size": config.operations.max_batch_orders,
        "driver_repositioning_frequency": config.dispatch.epoch_minutes,
        "store_capacity": config.simulation.store_operations.staging_slots_per_store,
    }
    if factor.name == "number_of_stores":
        if not isinstance(value, (int, float)) or int(value) != value or value < 1:
            raise ConfigurationError("number_of_stores baseline must be a positive whole number")
        return
    if factor.name == "hourly_demand_distribution":
        if any(item not in HOURLY_PROFILES for item in factor.levels.values()):
            raise ConfigurationError("hourly profiles must be flat, baseline, or evening_peak")
    if factor.name not in expected:
        return
    target = expected[factor.name]
    if isinstance(target, str):
        if value != target:
            raise ConfigurationError(f"{factor.name} baseline must be {target}")
        return
    if isinstance(value, str) or abs(float(value) - float(target)) > 1e-9:
        raise ConfigurationError(f"{factor.name} baseline must equal the configured value {target}")


def _optimization(raw: object, factors: dict[str, Factor]) -> OptimizationPlan:
    data = _mapping(raw, "experiments.optimization")
    _exact_keys(data, {"pickers_per_store", "driver_count", "sla_share_rule", "note"}, "experiments.optimization")
    pickers = _ints(data["pickers_per_store"], "optimization.pickers_per_store", 1, 20)
    drivers = _ints(data["driver_count"], "optimization.driver_count", 1, 40)
    if factors["picking_capacity"].baseline_value not in pickers or factors["number_of_drivers"].baseline_value not in drivers:
        raise ConfigurationError("the optimization grid must include the baseline pickers and drivers")
    rule = _number(data["sla_share_rule"], "optimization.sla_share_rule")
    if not 0 < rule <= 1:
        raise ConfigurationError("optimization.sla_share_rule must be greater than 0 and at most 1")
    return OptimizationPlan(pickers, drivers, rule, _string(data["note"], "optimization.note"))


def _ints(raw: object, where: str, low: int, high: int) -> tuple[int, ...]:
    if not isinstance(raw, list) or len(raw) < 2:
        raise ConfigurationError(f"{where} must list at least two values")
    values = tuple(_nonnegative_int(item, where) for item in raw)
    if len(set(values)) != len(values) or any(not low <= item <= high for item in values):
        raise ConfigurationError(f"{where} values must be distinct and from {low} through {high}")
    return tuple(sorted(values))


def _paths(raw: object, project_root: Path) -> dict[str, str]:
    data = _mapping(raw, "experiments.outputs")
    _exact_keys(data, set(OUTPUT_NAMES), "experiments.outputs")
    paths = {}
    for key, filename in OUTPUT_NAMES.items():
        relative = _string(data[key], f"experiments.outputs.{key}")
        if Path(relative).name != filename:
            raise ConfigurationError(f"experiments.outputs.{key} must be named {filename}")
        resolve_inside(project_root, relative, where=f"experiments.outputs.{key}")
        paths[key] = relative
    return paths
