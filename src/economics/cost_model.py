"""Daily operating cost of one simulated run.

Each formula component turns Phase 7 activity (paid minutes, road miles,
vehicles in service) into dollars with the parameters in ``costs.yaml``. A
component also reports the part of its cost that moves with order volume, so
the rest is the fixed cost of the configured staffing and fleet. Components
left not estimated are excluded from every total.
"""

from dataclasses import dataclass

from utils.cost_config import CostsConfig
from utils.exceptions import ProjectError

SIMULATION_COLUMNS = (
    "run_id",
    "scenario",
    "strategy_id",
    "replication",
    "orders_received",
    "orders_completed",
    "picker_capacity_minutes",
    "picker_minutes_after_close",
    "packing_minutes",
    "driver_scheduled_minutes",
    "driver_busy_minutes",
    "driver_idle_minutes",
    "driver_overtime_minutes",
    "driver_miles",
    "vehicles_used",
    "basket_value_delivered_usd",
    "data_class",
)


@dataclass(frozen=True)
class Formula:
    text: str
    parameters: tuple[str, ...]
    inputs: tuple[str, ...]
    behavior: str


FORMULAS = {
    "picker_wages": Formula(
        "picker_hourly_wage_usd * labor_burden_multiplier * (picker_capacity_minutes "
        "+ overtime_pay_multiplier * picker_minutes_after_close - packing_minutes) / 60",
        ("picker_hourly_wage_usd", "labor_burden_multiplier", "overtime_pay_multiplier"),
        ("picker_capacity_minutes", "picker_minutes_after_close", "packing_minutes"),
        "fixed picker shifts; after-close minutes vary with volume",
    ),
    "packing_labor": Formula(
        "picker_hourly_wage_usd * labor_burden_multiplier * packing_minutes / 60",
        ("picker_hourly_wage_usd", "labor_burden_multiplier"),
        ("packing_minutes",),
        "fixed; an allocation of paid picker time",
    ),
    "driver_wages": Formula(
        "driver_hourly_wage_usd * labor_burden_multiplier * (driver_busy_minutes "
        "+ (overtime_pay_multiplier - 1) * driver_overtime_minutes) / 60",
        ("driver_hourly_wage_usd", "labor_burden_multiplier", "overtime_pay_multiplier"),
        ("driver_busy_minutes", "driver_overtime_minutes"),
        "fixed driver shifts; minutes after shift end vary with volume",
    ),
    "paid_idle_time": Formula(
        "driver_hourly_wage_usd * labor_burden_multiplier * driver_idle_minutes / 60",
        ("driver_hourly_wage_usd", "labor_burden_multiplier"),
        ("driver_idle_minutes",),
        "fixed; the unused part of paid shifts",
    ),
    "fuel": Formula(
        "driver_miles / vehicle_fuel_economy_mpg * gasoline_usd_per_gallon",
        ("vehicle_fuel_economy_mpg", "gasoline_usd_per_gallon"),
        ("driver_miles",),
        "variable",
    ),
    "vehicle_maintenance": Formula(
        "driver_miles * maintenance_usd_per_mile",
        ("maintenance_usd_per_mile",),
        ("driver_miles",),
        "variable",
    ),
    "insurance": Formula(
        "vehicles_used * insurance_usd_per_vehicle_year / vehicle_cost_days_per_year",
        ("insurance_usd_per_vehicle_year", "vehicle_cost_days_per_year"),
        ("vehicles_used",),
        "fixed per vehicle",
    ),
    "vehicle_depreciation_or_leasing": Formula(
        "vehicles_used * depreciation_usd_per_vehicle_year / vehicle_cost_days_per_year",
        ("depreciation_usd_per_vehicle_year", "vehicle_cost_days_per_year"),
        ("vehicles_used",),
        "fixed per vehicle",
    ),
    "vehicle_license_registration_taxes": Formula(
        "vehicles_used * license_registration_taxes_usd_per_vehicle_year / vehicle_cost_days_per_year",
        ("license_registration_taxes_usd_per_vehicle_year", "vehicle_cost_days_per_year"),
        ("vehicles_used",),
        "fixed per vehicle",
    ),
}
DRIVER_LABOR = ("driver_wages", "paid_idle_time")
PICKER_LABOR = ("picker_wages", "packing_labor")
VEHICLE_COSTS = ("vehicle_maintenance", "insurance", "vehicle_depreciation_or_leasing", "vehicle_license_registration_taxes")


@dataclass(frozen=True)
class RunCost:
    """Dollars per component for one run. ``None`` marks a component that is not estimated."""

    amounts: dict[str, float | None]
    variable: dict[str, float]

    @property
    def total(self) -> float:
        return sum(value for value in self.amounts.values() if value is not None)

    @property
    def variable_total(self) -> float:
        return sum(self.variable.values())

    @property
    def fixed_total(self) -> float:
        return self.total - self.variable_total

    def subtotal(self, names) -> float:
        return sum(self.amounts[name] or 0.0 for name in names)


def run_cost(row, costs: CostsConfig) -> RunCost:
    """Cost of one simulated day from one ``simulation_summary`` row."""
    p = {name: parameter.value for name, parameter in costs.parameters.items()}
    x = {name: _activity(row, name) for name in SIMULATION_COLUMNS if name not in {"run_id", "scenario", "strategy_id", "data_class"}}
    picker_rate = p["picker_hourly_wage_usd"] * p["labor_burden_multiplier"]
    driver_rate = p["driver_hourly_wage_usd"] * p["labor_burden_multiplier"]
    overtime = p["overtime_pay_multiplier"]
    per_vehicle_day = x["vehicles_used"] / p["vehicle_cost_days_per_year"]
    packing = picker_rate * x["packing_minutes"] / 60.0
    picker_after_close = picker_rate * overtime * x["picker_minutes_after_close"] / 60.0
    driver_overtime = driver_rate * overtime * x["driver_overtime_minutes"] / 60.0
    fuel = x["driver_miles"] / p["vehicle_fuel_economy_mpg"] * p["gasoline_usd_per_gallon"]
    maintenance = x["driver_miles"] * p["maintenance_usd_per_mile"]
    formulas = {
        "picker_wages": (picker_rate * x["picker_capacity_minutes"] / 60.0 + picker_after_close - packing, picker_after_close),
        "packing_labor": (packing, 0.0),
        "driver_wages": (
            driver_rate * (x["driver_busy_minutes"] + (overtime - 1.0) * x["driver_overtime_minutes"]) / 60.0,
            driver_overtime,
        ),
        "paid_idle_time": (driver_rate * x["driver_idle_minutes"] / 60.0, 0.0),
        "fuel": (fuel, fuel),
        "vehicle_maintenance": (maintenance, maintenance),
        "insurance": (per_vehicle_day * p["insurance_usd_per_vehicle_year"], 0.0),
        "vehicle_depreciation_or_leasing": (per_vehicle_day * p["depreciation_usd_per_vehicle_year"], 0.0),
        "vehicle_license_registration_taxes": (per_vehicle_day * p["license_registration_taxes_usd_per_vehicle_year"], 0.0),
    }
    if set(formulas) != set(FORMULAS):
        raise ProjectError("every formula component needs a documented formula")
    amounts: dict[str, float | None] = {}
    variable: dict[str, float] = {}
    for component in costs.components:
        if component.method == "formula":
            amount, varying = formulas[component.name]
            if amount < -1e-9:
                raise ProjectError(f"{component.name} is negative for run {row['run_id']}")
            amounts[component.name] = max(0.0, amount)
            variable[component.name] = varying
        elif component.method == "daily_amount":
            amounts[component.name] = float(component.daily_amount_usd)
            variable[component.name] = 0.0
        else:
            amounts[component.name] = None
    return RunCost(amounts=amounts, variable=variable)


def revenue_per_completed_order(row, fee: float, margin_share: float) -> float:
    """Assumed revenue: the fee plus the assumed margin share of the mean delivered basket."""
    completed = _activity(row, "orders_completed")
    if completed <= 0:
        return 0.0
    return fee + margin_share * _activity(row, "basket_value_delivered_usd") / completed


def break_even_orders(fixed_daily: float, revenue_per_order: float, variable_per_order: float) -> float | None:
    """Completed orders per day at which assumed revenue covers estimated cost. None if never."""
    contribution = revenue_per_order - variable_per_order
    if contribution <= 0:
        return None
    return fixed_daily / contribution


def _activity(row, name: str) -> float:
    try:
        value = float(row[name])
    except (KeyError, TypeError, ValueError) as exc:
        raise ProjectError(f"simulation_summary is missing a numeric {name}. Re-run Phase 7.") from exc
    if value < 0:
        raise ProjectError(f"simulation_summary {name} is negative")
    return value
