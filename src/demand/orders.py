"""Synthetic grocery orders from a per-household Poisson process.

The Poisson mean is an assumption in ``config/demand.yaml``. A draw from that
process is not an observed retailer arrival series. Timestamps use the
configured local operating day and the configured hourly weights.
"""

import math

import numpy as np
import pandas as pd

from demand.randomness import seeded_generator
from utils.exceptions import ProjectError

ORDER_COLUMNS = (
    "order_id",
    "household_id",
    "order_timestamp",
    "timestamp_basis",
    "assigned_store_id",
    "assignment_status",
    "unserved_reason",
    "basket_value",
    "item_count",
    "estimated_pick_time",
    "priority",
    "demand_scenario",
    "random_seed",
    "data_class",
)


def lognormal_mu_sigma(mean: float, coefficient_of_variation: float) -> tuple[float, float]:
    """Parameters of a lognormal whose mean and coefficient of variation match."""
    if mean <= 0 or coefficient_of_variation <= 0:
        raise ProjectError("basket mean and coefficient of variation must be positive")
    variance = math.log(1.0 + coefficient_of_variation**2)
    sigma = math.sqrt(variance)
    mu = math.log(mean) - 0.5 * variance
    return mu, sigma


def pick_time_minutes(base_minutes: float, minutes_per_item: float, item_count: int) -> float:
    """Estimated picking time. The item count must already be at least one."""
    if item_count < 1:
        raise ProjectError("pick time requires at least one item")
    if base_minutes <= 0 or minutes_per_item <= 0:
        raise ProjectError("pick-time rates must be positive")
    return base_minutes + minutes_per_item * item_count


def generate_orders(
    households: pd.DataFrame,
    *,
    scenario: str,
    mean_orders: float,
    item_mean: float,
    basket_mean: float,
    basket_cv: float,
    pick_base_minutes: float,
    pick_minutes_per_item: float,
    hourly_weights: tuple[float, ...],
    operating_day: str,
    timestamp_basis: str,
    peak_hours: tuple[int, ...],
    priority_peak: str,
    priority_standard: str,
    random_seed: int,
    seed_offset: int,
) -> pd.DataFrame:
    """Draw one scenario. Store assignment is left blank for Phase 4.

    Random calls stay in this order: order counts, hours, minutes, item
    counts, basket values. Changing the order would change the seed stream.
    """
    if mean_orders <= 0:
        raise ProjectError("mean orders per household must be positive")
    if len(hourly_weights) != 24:
        raise ProjectError("hourly weights must cover 24 hours")
    weight_sum = float(sum(hourly_weights))
    if weight_sum <= 0:
        raise ProjectError("hourly weights must not all be zero")
    required = {"household_id", "demand_weight"}
    missing = required - set(households.columns)
    if missing:
        raise ProjectError(f"households are missing columns: {sorted(missing)}")
    frame = households.sort_values("household_id")
    household_ids = frame["household_id"].astype(str).to_numpy()
    demand_weight = frame["demand_weight"].astype(float).to_numpy()
    if np.any(demand_weight < 0):
        raise ProjectError("demand weights cannot be negative")
    generator = seeded_generator(random_seed, seed_offset)
    counts = generator.poisson(mean_orders * demand_weight)
    order_count = int(counts.sum())
    if order_count == 0:
        return pd.DataFrame(columns=list(ORDER_COLUMNS))
    repeated_ids = np.repeat(household_ids, counts)
    probabilities = np.array(hourly_weights, dtype=float) / weight_sum
    hours = generator.choice(np.arange(24), size=order_count, p=probabilities)
    minutes = generator.integers(0, 60, size=order_count)
    items = np.maximum(generator.poisson(item_mean, size=order_count), 1).astype(int)
    mu, sigma = lognormal_mu_sigma(basket_mean, basket_cv)
    baskets = np.round(generator.lognormal(mu, sigma, size=order_count), 2)
    peak = set(peak_hours)
    rows = []
    for index in range(order_count):
        hour = int(hours[index])
        item_count = int(items[index])
        rows.append(
            {
                "order_id": f"ord-{scenario}-{index + 1:06d}",
                "household_id": str(repeated_ids[index]),
                "order_timestamp": f"{operating_day}T{hour:02d}:{int(minutes[index]):02d}:00",
                "timestamp_basis": timestamp_basis,
                "assigned_store_id": "",
                "assignment_status": "pending_store_assignment",
                "unserved_reason": "",
                "basket_value": float(baskets[index]),
                "item_count": item_count,
                "estimated_pick_time": round(
                    pick_time_minutes(pick_base_minutes, pick_minutes_per_item, item_count),
                    2,
                ),
                "priority": priority_peak if hour in peak else priority_standard,
                "demand_scenario": scenario,
                "random_seed": random_seed,
                "data_class": "synthetic",
            }
        )
    return pd.DataFrame(rows, columns=list(ORDER_COLUMNS))
