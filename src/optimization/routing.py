"""Drop sequence for one trip.

A trip leaves the store with one to three orders. Every drop order is
enumerated, so the chosen sequence is exact for the trip cost below. With at
most three orders there are at most six sequences.

Trip cost for one sequence, in minutes:

    route minutes from store to the last drop (plus the return leg when the
    strategy returns to a home store) + lateness_weight * total lateness

Lateness of an order is max(0, drop time - deadline). A sequence is
infeasible when a leg has no directed path or a drop is later than the
order's latest allowed time.
"""

import itertools
import math
from dataclasses import dataclass

from optimization.node_times import NodeTimes
from utils.exceptions import ProjectError


@dataclass(frozen=True)
class Stop:
    order_id: str
    node: object
    deadline: float
    latest: float


@dataclass(frozen=True)
class RoutePlan:
    sequence: tuple[Stop, ...]
    drop_times: tuple[float, ...]
    last_drop: float
    finish: float
    route_minutes: float
    return_minutes: float
    lateness_minutes: float
    cost: float


def best_route(
    times: NodeTimes,
    store_node,
    pickup_time: float,
    stops: list[Stop],
    lateness_weight: float,
    return_node=None,
) -> RoutePlan | None:
    """Best drop sequence after pickup, or None when no sequence is feasible."""
    if not 1 <= len(stops) <= 3:
        raise ProjectError("a trip carries one to three orders")
    if len({stop.order_id for stop in stops}) != len(stops):
        raise ProjectError("a trip cannot list the same order twice")
    best: RoutePlan | None = None
    for sequence in itertools.permutations(stops):
        plan = _evaluate(times, store_node, pickup_time, sequence, lateness_weight, return_node)
        if plan is None:
            continue
        if best is None or (plan.cost, _ids(plan)) < (best.cost, _ids(best)):
            best = plan
    return best


def _evaluate(times, store_node, pickup_time, sequence, lateness_weight, return_node) -> RoutePlan | None:
    clock = pickup_time
    position = store_node
    drop_times = []
    lateness = 0.0
    for stop in sequence:
        leg = times.time(position, stop.node)
        if not math.isfinite(leg):
            return None
        clock += leg
        if clock > stop.latest + 1e-9:
            return None
        drop_times.append(clock)
        lateness += max(0.0, clock - stop.deadline)
        position = stop.node
    last_drop = clock
    return_minutes = 0.0
    if return_node is not None:
        return_minutes = times.time(position, return_node)
        if not math.isfinite(return_minutes):
            return None
    route_minutes = last_drop - pickup_time + return_minutes
    return RoutePlan(
        sequence=tuple(sequence),
        drop_times=tuple(drop_times),
        last_drop=last_drop,
        finish=last_drop + return_minutes,
        route_minutes=route_minutes,
        return_minutes=return_minutes,
        lateness_minutes=lateness,
        cost=route_minutes + lateness_weight * lateness,
    )


def _ids(plan: RoutePlan) -> tuple[str, ...]:
    return tuple(stop.order_id for stop in plan.sequence)
