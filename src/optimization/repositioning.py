"""Idle-driver repositioning rule for the dynamic strategy.

Predicted demand at store s over the next H minutes is the configured order
rate for the scenario, times the households assigned to s in Phase 4, times
the share of the hourly weights that falls inside the window:

    E[s] = rate * households[s] * sum_h (w[h] / sum w) * overlap(h) / 60

That is the expectation of the demand assumption, not a look at the orders
that will arrive. With k[s] other idle drivers already at or heading to s,

    p[s] = P(N >= k[s] + 1),  N ~ Poisson(E[s])

is the chance that s receives an order that no idle driver there can take.
A position x is valued by the expected travel to reach those orders:

    V(x) = sum_s p[s] * T(x, s)

An idle driver at x moves to candidate c only when

    V(x) - V(c) > reposition_weight * T(x, c)   and   T(x, c) <= max_minutes,

so the expected saving must exceed the travel time spent on the move, scaled
by the weight for being unavailable. The driver cannot take an order while the
move is under way.
"""

import math
from dataclasses import dataclass

from optimization.node_times import NodeTimes
from utils.exceptions import ProjectError


@dataclass(frozen=True)
class RepositionDecision:
    driver_id: str
    target_id: str
    target_node: object
    travel_minutes: float
    expected_saving: float


def expected_store_orders(
    now: float,
    horizon_minutes: float,
    rate_per_household_day: float,
    households_by_store: dict[str, int],
    hourly_weights: tuple[float, ...],
) -> dict[str, float]:
    """Expected orders at each store inside (now, now + horizon]."""
    if len(hourly_weights) != 24 or sum(hourly_weights) <= 0:
        raise ProjectError("hourly weights must cover 24 hours")
    total = float(sum(hourly_weights))
    share = 0.0
    start = now
    end = now + horizon_minutes
    hour = int(start // 60)
    while start < end - 1e-12:
        boundary = min(end, (hour + 1) * 60.0)
        weight = hourly_weights[hour % 24] / total
        share += weight * (boundary - start) / 60.0
        start = boundary
        hour += 1
    return {store_id: rate_per_household_day * count * share for store_id, count in households_by_store.items()}


def shortage_probability(expected: float, idle_drivers: int) -> float:
    """P(N >= idle_drivers + 1) for N ~ Poisson(expected)."""
    if expected < 0 or idle_drivers < 0:
        raise ProjectError("expected demand and idle drivers cannot be negative")
    if expected == 0:
        return 0.0
    term = math.exp(-expected)
    cumulative = term
    for count in range(1, idle_drivers + 1):
        term *= expected / count
        cumulative += term
    return max(0.0, 1.0 - cumulative)


def position_value(times: NodeTimes, node, store_nodes: dict[str, object], probabilities: dict[str, float]) -> float:
    value = 0.0
    for store_id, probability in probabilities.items():
        if probability <= 0:
            continue
        travel = times.time(node, store_nodes[store_id])
        if not math.isfinite(travel):
            return math.inf
        value += probability * travel
    return value


def choose_repositions(
    times: NodeTimes,
    idle: list[dict],
    expected: dict[str, float],
    store_nodes: dict[str, object],
    *,
    reposition_weight: float,
    max_minutes: float,
    now: float,
) -> list[RepositionDecision]:
    """Apply the rule to idle drivers in id order.

    Each item in ``idle`` has driver_id, node, candidates (a mapping from
    location id to node), eligible_store_ids, and shift_end_minute.
    """
    decisions: list[RepositionDecision] = []
    placed: dict[str, int] = {store_id: 0 for store_id in store_nodes}
    node_store = {node: store_id for store_id, node in store_nodes.items()}
    for item in idle:
        store_id = node_store.get(item["node"])
        if store_id is not None:
            placed[store_id] += 1
    for item in sorted(idle, key=lambda entry: entry["driver_id"]):
        own_store = node_store.get(item["node"])
        counts = dict(placed)
        if own_store is not None:
            counts[own_store] -= 1
        eligible = [store_id for store_id in store_nodes if store_id in item["eligible_store_ids"]]
        probabilities = {
            store_id: shortage_probability(expected.get(store_id, 0.0), max(counts[store_id], 0))
            for store_id in eligible
        }
        here = position_value(times, item["node"], store_nodes, probabilities)
        best = None
        for target_id, target_node in sorted(item["candidates"].items()):
            if target_node == item["node"]:
                continue
            travel = times.time(item["node"], target_node)
            if not math.isfinite(travel) or travel > max_minutes or now + travel > item["shift_end_minute"]:
                continue
            there = position_value(times, target_node, store_nodes, probabilities)
            if not math.isfinite(there):
                continue
            saving = (here - there) if math.isfinite(here) else math.inf
            margin = saving - reposition_weight * travel
            if saving > 0 and margin > 0 and (best is None or margin > best[0]):
                best = (margin, target_id, target_node, travel, saving)
        if best is None:
            continue
        _margin, target_id, target_node, travel, saving = best
        decisions.append(
            RepositionDecision(
                driver_id=item["driver_id"],
                target_id=target_id,
                target_node=target_node,
                travel_minutes=travel,
                expected_saving=saving,
            )
        )
        if own_store is not None:
            placed[own_store] -= 1
        target_store = node_store.get(target_node)
        if target_store is not None:
            placed[target_store] += 1
    return decisions
