"""Phase 8 operating-cost settings.

A parameter is sourced, derived from a source, or assumed. A sourced or derived
parameter must name a retrieved dataset in ``data_sources.yaml`` with its
series, period, and geography. An assumed parameter must have no source and
must explain itself. A cost component is computed by its formula, set to a
stated daily amount, or left not estimated. Null is never read as zero.
"""

from dataclasses import dataclass
from pathlib import Path

from utils.config import _exact_keys, _mapping, _number, _optional_string, _string
from utils.data_classes import DataClass
from utils.exceptions import ConfigurationError
from utils.paths import resolve_inside

CATEGORIES = ("store_fulfillment", "last_mile_delivery", "other_operating")
COST_COMPONENTS = {
    "picker_wages": "store_fulfillment",
    "packing_labor": "store_fulfillment",
    "order_staging": "store_fulfillment",
    "store_operating_overhead": "store_fulfillment",
    "driver_wages": "last_mile_delivery",
    "paid_idle_time": "last_mile_delivery",
    "fuel": "last_mile_delivery",
    "vehicle_maintenance": "last_mile_delivery",
    "insurance": "last_mile_delivery",
    "vehicle_depreciation_or_leasing": "last_mile_delivery",
    "dispatch_technology": "other_operating",
    "administrative_overhead": "other_operating",
    "customer_support": "other_operating",
    "vehicle_license_registration_taxes": "other_operating",
}
FORMULA_COMPONENTS = {
    "picker_wages",
    "packing_labor",
    "driver_wages",
    "paid_idle_time",
    "fuel",
    "vehicle_maintenance",
    "insurance",
    "vehicle_depreciation_or_leasing",
    "vehicle_license_registration_taxes",
}
METHODS = ("formula", "daily_amount", "not_estimated")
BASES = ("sourced", "derived_from_source", "assumed")
PARAMETER_FIELDS = {"value", "unit", "basis", "source_id", "source_detail", "reference_period", "geography", "note"}
PARAMETER_RANGES = {
    "driver_hourly_wage_usd": (0.0, 200.0),
    "picker_hourly_wage_usd": (0.0, 200.0),
    "labor_burden_multiplier": (1.0, 3.0),
    "overtime_pay_multiplier": (1.0, 3.0),
    "gasoline_usd_per_gallon": (0.0, 20.0),
    "vehicle_fuel_economy_mpg": (1.0, 150.0),
    "maintenance_usd_per_mile": (0.0, 5.0),
    "insurance_usd_per_vehicle_year": (0.0, 50000.0),
    "depreciation_usd_per_vehicle_year": (0.0, 100000.0),
    "license_registration_taxes_usd_per_vehicle_year": (0.0, 20000.0),
    "vehicle_cost_days_per_year": (1.0, 366.0),
    "operating_days_per_month": (1.0, 31.0),
    "delivery_fee_usd_per_order": (0.0, 100.0),
    "basket_margin_share": (0.0, 1.0),
}
REVENUE_PARAMETERS = ("delivery_fee_usd_per_order", "basket_margin_share")
OUTPUT_NAMES = {
    "cost_breakdown": "cost_breakdown.csv",
    "strategy_cost_comparison": "strategy_cost_comparison.csv",
    "break_even_analysis": "break_even_analysis.csv",
    "financial_summary": "financial_summary.html",
}


@dataclass(frozen=True)
class CostParameter:
    name: str
    value: float
    unit: str
    basis: str
    source_id: str | None
    source_detail: str | None
    reference_period: str | None
    geography: str | None
    note: str


@dataclass(frozen=True)
class CostComponent:
    name: str
    category: str
    method: str
    daily_amount_usd: float | None
    note: str


@dataclass(frozen=True)
class CostsConfig:
    data_class: DataClass
    currency: str
    simulation_summary: str
    parameters: dict[str, CostParameter]
    components: tuple[CostComponent, ...]
    sensitivity: dict[str, tuple[float, ...]]
    output_paths: dict[str, str]
    note: str

    def value(self, name: str) -> float:
        if name not in self.parameters:
            raise ConfigurationError(f"Unknown cost parameter '{name}'. Known: {', '.join(self.parameters)}")
        return self.parameters[name].value

    def component(self, name: str) -> CostComponent:
        for item in self.components:
            if item.name == name:
                return item
        raise ConfigurationError(f"Unknown cost component '{name}'")

    def resolved_outputs(self, project_root: Path) -> dict[str, Path]:
        return {
            name: resolve_inside(project_root, relative, where=f"costs.outputs.{name}")
            for name, relative in self.output_paths.items()
        }

    def resolved_summary(self, project_root: Path) -> Path:
        return resolve_inside(project_root, self.simulation_summary, where="costs.inputs.simulation_summary")


def parse_costs(raw: object, project_root: Path, data_sources) -> CostsConfig:
    """Validate ``config/costs.yaml`` against the source register."""
    data = _mapping(raw, "costs.yaml")
    _exact_keys(
        data,
        {"data_class", "currency", "inputs", "outputs", "parameters", "components", "sensitivity", "note"},
        "costs.yaml",
    )
    try:
        data_class = DataClass.parse(data["data_class"], where="costs.yaml")
    except ValueError as exc:
        raise ConfigurationError(str(exc)) from exc
    if data_class is not DataClass.ASSUMED_INPUT:
        raise ConfigurationError("costs.yaml data_class must be assumed_input")
    if _string(data["currency"], "costs.currency") != "USD":
        raise ConfigurationError("costs.currency must be USD")
    inputs = _mapping(data["inputs"], "costs.inputs")
    _exact_keys(inputs, {"simulation_summary"}, "costs.inputs")
    summary = _string(inputs["simulation_summary"], "costs.inputs.simulation_summary")
    if Path(summary).name != "simulation_summary.csv":
        raise ConfigurationError("costs.inputs.simulation_summary must be the Phase 7 simulation_summary.csv")
    resolve_inside(project_root, summary, where="costs.inputs.simulation_summary")
    parameters = _parameters(data["parameters"], data_sources)
    return CostsConfig(
        data_class=data_class,
        currency="USD",
        simulation_summary=summary,
        parameters=parameters,
        components=_components(data["components"]),
        sensitivity=_sensitivity(data["sensitivity"], parameters),
        output_paths=_output_paths(data["outputs"], project_root),
        note=_string(data["note"], "costs.note"),
    )


def _parameters(raw: object, data_sources) -> dict[str, CostParameter]:
    data = _mapping(raw, "costs.parameters")
    _exact_keys(data, set(PARAMETER_RANGES), "costs.parameters")
    retrieved = {item.id for item in data_sources.datasets if item.status == "retrieved"}
    parameters = {}
    for name, (low, high) in PARAMETER_RANGES.items():
        where = f"costs.parameters.{name}"
        entry = _mapping(data[name], where)
        _exact_keys(entry, PARAMETER_FIELDS, where)
        if entry["value"] is None:
            raise ConfigurationError(f"{where}.value is required; the model has no default")
        value = _number(entry["value"], f"{where}.value")
        if not low <= value <= high:
            raise ConfigurationError(f"{where}.value must be from {low:g} through {high:g}")
        basis = _string(entry["basis"], f"{where}.basis")
        if basis not in BASES:
            raise ConfigurationError(f"{where}.basis must be one of {', '.join(BASES)}")
        source_id = _optional_string(entry["source_id"], f"{where}.source_id")
        detail = _optional_string(entry["source_detail"], f"{where}.source_detail")
        period = _optional_string(entry["reference_period"], f"{where}.reference_period")
        geography = _optional_string(entry["geography"], f"{where}.geography")
        if basis == "assumed":
            if source_id is not None:
                raise ConfigurationError(f"{where} is assumed, so source_id must be null")
        else:
            if source_id not in retrieved:
                raise ConfigurationError(f"{where} is {basis}, so source_id must name a retrieved dataset in data_sources.yaml")
            if detail is None or period is None or geography is None:
                raise ConfigurationError(f"{where} is {basis}, so source_detail, reference_period, and geography are required")
        if name in REVENUE_PARAMETERS and basis != "assumed":
            raise ConfigurationError(f"{where} is a revenue assumption and must stay assumed")
        parameters[name] = CostParameter(
            name=name,
            value=value,
            unit=_string(entry["unit"], f"{where}.unit"),
            basis=basis,
            source_id=source_id,
            source_detail=detail,
            reference_period=period,
            geography=geography,
            note=_string(entry["note"], f"{where}.note"),
        )
    return parameters


def _components(raw: object) -> tuple[CostComponent, ...]:
    data = _mapping(raw, "costs.components")
    _exact_keys(data, set(COST_COMPONENTS), "costs.components")
    components = []
    for name, category in COST_COMPONENTS.items():
        where = f"costs.components.{name}"
        entry = _mapping(data[name], where)
        _exact_keys(entry, {"category", "method", "daily_amount_usd", "note"}, where)
        if _string(entry["category"], f"{where}.category") != category:
            raise ConfigurationError(f"{where}.category must be {category}")
        method = _string(entry["method"], f"{where}.method")
        if method not in METHODS:
            raise ConfigurationError(f"{where}.method must be one of {', '.join(METHODS)}")
        if method == "formula" and name not in FORMULA_COMPONENTS:
            raise ConfigurationError(f"{where} has no formula; use daily_amount or not_estimated")
        amount = entry["daily_amount_usd"]
        if method == "daily_amount":
            if amount is None:
                raise ConfigurationError(f"{where} uses daily_amount, so daily_amount_usd is required")
            amount = _number(amount, f"{where}.daily_amount_usd")
            if amount < 0:
                raise ConfigurationError(f"{where}.daily_amount_usd must be zero or more")
        elif amount is not None:
            raise ConfigurationError(f"{where} uses {method}, so daily_amount_usd must be null")
        components.append(
            CostComponent(
                name=name,
                category=category,
                method=method,
                daily_amount_usd=amount,
                note=_string(entry["note"], f"{where}.note"),
            )
        )
    return tuple(components)


def _sensitivity(raw: object, parameters: dict[str, CostParameter]) -> dict[str, tuple[float, ...]]:
    data = _mapping(raw, "costs.sensitivity")
    _exact_keys(data, set(REVENUE_PARAMETERS), "costs.sensitivity")
    grid = {}
    for name in REVENUE_PARAMETERS:
        values = data[name]
        if not isinstance(values, list) or not values:
            raise ConfigurationError(f"costs.sensitivity.{name} must be a non-empty list")
        low, high = PARAMETER_RANGES[name]
        numbers = tuple(_number(item, f"costs.sensitivity.{name} item") for item in values)
        if any(not low <= item <= high for item in numbers) or len(set(numbers)) != len(numbers):
            raise ConfigurationError(f"costs.sensitivity.{name} values must be distinct and from {low:g} through {high:g}")
        if parameters[name].value not in numbers:
            raise ConfigurationError(f"costs.sensitivity.{name} must include the base value {parameters[name].value:g}")
        grid[name] = tuple(sorted(numbers))
    return grid


def _output_paths(raw: object, project_root: Path) -> dict[str, str]:
    data = _mapping(raw, "costs.outputs")
    _exact_keys(data, set(OUTPUT_NAMES), "costs.outputs")
    paths = {}
    for key, filename in OUTPUT_NAMES.items():
        relative = _string(data[key], f"costs.outputs.{key}")
        if Path(relative).name != filename:
            raise ConfigurationError(f"costs.outputs.{key} must be named {filename}")
        resolve_inside(project_root, relative, where=f"costs.outputs.{key}")
        paths[key] = relative
    return paths
