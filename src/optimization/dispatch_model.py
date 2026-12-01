"""One dispatch round: candidate trips and the assignment model.

Sets for one round at time t:

- D: drivers that are on shift and in the ``available`` state.
- O: orders that have arrived, are not yet dispatched, and are close enough to
  ready that a driver would wait at most the lookahead at the store.
- B: candidate trips. A trip is one order, or two or three orders from one
  store whose ready times differ by at most the batch window.

Decision variables:

- x[d, b] = 1 when driver d takes trip b. Created only for feasible pairs.
- y[o] in [0, 1] = 1 when order o is left for a later round.

Objective, in minutes:

    minimize  sum c[d, b] * x[d, b] + sum p[o] * y[o]

    c[d, b] = driver minutes from t to the end of the trip (travel to the
              store, waiting for readiness, drops, and the return leg for a
              store-anchored driver)
            + lateness_weight * minutes past each order's deadline
            + balance_weight * hours driver d has already worked today
    p[o]    = unserved_penalty + store_workload_weight * orders waiting at
              the order's store + lateness_weight * lateness that would
              accrue during one more round + unserved_penalty * urgency,
              where urgency rises from 0 to 1 as the order's slack before
              its latest time falls from urgency_window_minutes to zero

Constraints:

- sum_b x[d, b] <= 1 for each driver. One trip at a time.
- sum_{d, b containing o} x[d, b] + y[o] = 1 for each order.
- x[d, b] exists only when the driver may serve the store under its strategy,
  the store is reachable, the wait at the store is within the lookahead, every
  drop is within the order's latest time, and the trip ends by shift end.

HiGHS solves the integer program through ``scipy.optimize.milp``. Status
``optimal`` with a zero gap means the round is solved exactly for this model.
The day is a sequence of rounds, so the day as a whole is not proven optimal.
"""

import itertools
import math
import time
from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, linear_sum_assignment, milp
from scipy.sparse import coo_matrix

from optimization.node_times import NodeTimes
from optimization.routing import RoutePlan, Stop, best_route
from utils.exceptions import ProjectError

MILP_STATUS = {
    0: "optimal",
    1: "iteration_or_time_limit",
    2: "infeasible",
    3: "unbounded",
    4: "other",
}


@dataclass
class OrderState:
    order_id: str
    household_id: str
    store_id: str
    store_node: object
    household_node: object
    zone_id: str
    created: float
    ready: float
    deadline: float
    latest: float
    status: str = "not_arrived"
    unserved_reason: str = ""
    trip_id: str = ""
    driver_id: str = ""
    dispatch_time: float | None = None
    pickup_time: float | None = None
    delivered_time: float | None = None
    batch_size: int = 0
    basket_value: float | None = None


@dataclass
class DriverView:
    index: int
    driver_id: str
    strategy_id: str
    node: object
    home_node: object
    returns_home: bool
    eligible_store_ids: frozenset
    zone_id: str
    shift_end_minute: float
    busy_minutes: float


@dataclass
class Candidate:
    driver: DriverView
    store_id: str
    store_node: object
    order_ids: tuple[str, ...]
    start: float
    arrive_store: float
    pickup: float
    wait: float
    plan: RoutePlan
    driver_minutes: float
    cost: float
    stops: tuple[Stop, ...] = field(default=())


@dataclass(frozen=True)
class RoundSettings:
    lookahead_minutes: float
    batch_window_minutes: float
    batch_candidate_limit: int
    max_batch_orders: int
    lateness_weight: float
    unserved_penalty: float
    store_workload_weight: float
    balance_weight_per_hour: float
    urgency_window_minutes: float = 0.0


@dataclass
class RoundResult:
    chosen: list[Candidate]
    status: str
    objective: float
    solve_seconds: float
    variables: int
    constraints: int
    mip_gap: float | None
    assignment_check_objective: float | None


def driver_may_serve(driver: DriverView, order: OrderState) -> bool:
    """Strategy rule for one order. Zone drivers also stay inside their zone."""
    if order.store_id not in driver.eligible_store_ids:
        return False
    if driver.strategy_id == "zone_based" and order.zone_id != driver.zone_id:
        return False
    return True


def store_bundles(orders: list[OrderState], settings: RoundSettings, batching: bool) -> list[tuple[OrderState, ...]]:
    """Single orders, plus same-store pairs and triples when batching is enabled."""
    bundles: list[tuple[OrderState, ...]] = [(order,) for order in sorted(orders, key=_order_key)]
    if not batching or settings.max_batch_orders < 2:
        return bundles
    by_store: dict[str, list[OrderState]] = {}
    for order in orders:
        by_store.setdefault(order.store_id, []).append(order)
    for store_id in sorted(by_store):
        pool = sorted(by_store[store_id], key=_order_key)[: settings.batch_candidate_limit]
        for size in range(2, settings.max_batch_orders + 1):
            for combo in itertools.combinations(pool, size):
                readies = [order.ready for order in combo]
                if max(readies) - min(readies) <= settings.batch_window_minutes + 1e-9:
                    bundles.append(combo)
    return bundles


def build_candidates(
    times: NodeTimes,
    drivers: list[DriverView],
    bundles: list[tuple[OrderState, ...]],
    now: float,
    settings: RoundSettings,
    store_nodes: dict | None = None,
) -> list[Candidate]:
    """Every feasible driver and trip pair for the round.

    When ``store_nodes`` is given, a trip that would leave the driver where no
    eligible store can be reached is infeasible, so a driver is never stranded.
    """
    candidates: list[Candidate] = []
    for driver in drivers:
        for bundle in bundles:
            if not all(driver_may_serve(driver, order) for order in bundle):
                continue
            store_node = bundle[0].store_node
            to_store = times.time(driver.node, store_node)
            if not math.isfinite(to_store):
                continue
            arrive = now + to_store
            ready = max(order.ready for order in bundle)
            if ready - arrive > settings.lookahead_minutes + 1e-9:
                continue
            pickup = max(arrive, ready)
            stops = [Stop(order.order_id, order.household_node, order.deadline, order.latest) for order in bundle]
            plan = best_route(
                times,
                store_node,
                pickup,
                stops,
                settings.lateness_weight,
                return_node=driver.home_node if driver.returns_home else None,
            )
            if plan is None or plan.finish > driver.shift_end_minute + 1e-9:
                continue
            if store_nodes is not None and not driver.returns_home:
                last = plan.sequence[-1].node
                if not any(
                    math.isfinite(times.time(last, store_nodes[store_id]))
                    for store_id in driver.eligible_store_ids
                    if store_id in store_nodes
                ):
                    continue
            driver_minutes = plan.finish - now
            cost = (
                driver_minutes
                + settings.lateness_weight * plan.lateness_minutes
                + settings.balance_weight_per_hour * driver.busy_minutes / 60.0
            )
            candidates.append(
                Candidate(
                    driver=driver,
                    store_id=bundle[0].store_id,
                    store_node=store_node,
                    order_ids=tuple(order.order_id for order in bundle),
                    start=now,
                    arrive_store=arrive,
                    pickup=pickup,
                    wait=pickup - arrive,
                    plan=plan,
                    driver_minutes=driver_minutes,
                    cost=cost,
                    stops=plan.sequence,
                )
            )
    return candidates


def deferral_penalties(
    orders: list[OrderState],
    backlog: dict[str, int],
    settings: RoundSettings,
    now: float,
    epoch_minutes: float,
    times: NodeTimes,
) -> dict[str, float]:
    """Cost of leaving each order for the next round.

    Every deferral pays the unserved penalty, the store-workload term, and the
    lateness that would accrue during one more round. Slack is the latest
    time minus the earliest possible delivery now. As slack falls from the
    urgency window to zero, an extra share of the unserved penalty, from zero
    to one, is added, because a deferred order near its latest time is likely
    to be lost.
    """
    penalties = {}
    following = now + epoch_minutes
    for order in orders:
        penalty = settings.unserved_penalty + settings.store_workload_weight * backlog.get(order.store_id, 0)
        leg = times.time(order.store_node, order.household_node)
        earliest_next = max(following, order.ready) + leg
        accrued = max(0.0, earliest_next - max(order.deadline, earliest_next - epoch_minutes))
        penalty += settings.lateness_weight * accrued
        slack = order.latest - (max(now, order.ready) + leg)
        if settings.urgency_window_minutes > 0:
            urgency = min(1.0, max(0.0, 1.0 - slack / settings.urgency_window_minutes))
            penalty += settings.unserved_penalty * urgency
        penalties[order.order_id] = penalty
    return penalties


def solve_milp(
    candidates: list[Candidate],
    orders: list[OrderState],
    drivers: list[DriverView],
    penalties: dict[str, float],
    *,
    time_limit_seconds: float,
    mip_rel_gap: float,
    check_assignment: bool,
) -> RoundResult:
    """Solve the round exactly with HiGHS and optionally cross-check singles with the Hungarian method."""
    order_ids = [order.order_id for order in orders]
    order_row = {order_id: position for position, order_id in enumerate(order_ids)}
    driver_row = {driver.driver_id: position for position, driver in enumerate(drivers)}
    n_x = len(candidates)
    n_y = len(order_ids)
    if n_y == 0:
        return RoundResult([], "no_orders", 0.0, 0.0, 0, 0, None, None)
    if n_x == 0:
        objective = float(sum(penalties[order_id] for order_id in order_ids))
        return RoundResult([], "no_feasible_trip", objective, 0.0, n_y, n_y, None, None)
    rows, cols, values = [], [], []
    for column, candidate in enumerate(candidates):
        rows.append(driver_row[candidate.driver.driver_id])
        cols.append(column)
        values.append(1.0)
        for order_id in candidate.order_ids:
            rows.append(len(drivers) + order_row[order_id])
            cols.append(column)
            values.append(1.0)
    for position in range(n_y):
        rows.append(len(drivers) + position)
        cols.append(n_x + position)
        values.append(1.0)
    matrix = coo_matrix((values, (rows, cols)), shape=(len(drivers) + n_y, n_x + n_y)).tocsr()
    lower = np.concatenate([np.zeros(len(drivers)), np.ones(n_y)])
    upper = np.ones(len(drivers) + n_y)
    costs = np.array([candidate.cost for candidate in candidates] + [penalties[order_id] for order_id in order_ids])
    integrality = np.concatenate([np.ones(n_x), np.zeros(n_y)])
    started = time.perf_counter()
    result = milp(
        costs,
        constraints=LinearConstraint(matrix, lower, upper),
        integrality=integrality,
        bounds=Bounds(np.zeros(n_x + n_y), np.ones(n_x + n_y)),
        options={"time_limit": time_limit_seconds, "mip_rel_gap": mip_rel_gap, "disp": False},
    )
    elapsed = time.perf_counter() - started
    status = MILP_STATUS.get(int(result.status), "other")
    if result.x is None:
        raise ProjectError(f"HiGHS returned no solution for a dispatch round: {result.message}")
    chosen = [candidate for column, candidate in enumerate(candidates) if result.x[column] > 0.5]
    _check_selection(chosen)
    check = None
    if check_assignment and all(len(candidate.order_ids) == 1 for candidate in candidates):
        check = assignment_objective(candidates, orders, drivers, penalties)
    return RoundResult(
        chosen=chosen,
        status=status,
        objective=float(result.fun),
        solve_seconds=elapsed,
        variables=n_x + n_y,
        constraints=len(drivers) + n_y,
        mip_gap=None if getattr(result, "mip_gap", None) is None else float(result.mip_gap),
        assignment_check_objective=check,
    )


def assignment_objective(
    candidates: list[Candidate],
    orders: list[OrderState],
    drivers: list[DriverView],
    penalties: dict[str, float],
) -> float:
    """Optimal value of a singles-only round by the Hungarian method.

    Rows are drivers and order slack rows. Columns are orders and driver idle
    columns. Assigning driver d to order o costs c[d, o] - p[o]. Every other
    pairing costs zero, and an infeasible pair costs a large constant that the
    method never needs to use. The round value is sum p[o] plus the matching.
    """
    big = 1e9
    n_d = len(drivers)
    n_o = len(orders)
    order_col = {order.order_id: position for position, order in enumerate(orders)}
    driver_row = {driver.driver_id: position for position, driver in enumerate(drivers)}
    matrix = np.zeros((n_d + n_o, n_o + n_d))
    matrix[:n_d, :n_o] = big
    for candidate in candidates:
        if len(candidate.order_ids) != 1:
            raise ProjectError("the Hungarian check applies to single-order trips only")
        row = driver_row[candidate.driver.driver_id]
        column = order_col[candidate.order_ids[0]]
        matrix[row, column] = min(matrix[row, column], candidate.cost - penalties[candidate.order_ids[0]])
    rows, cols = linear_sum_assignment(matrix)
    picked = matrix[rows, cols]
    if np.any(picked >= big / 2):
        raise ProjectError("the Hungarian check used an infeasible pair")
    return float(sum(penalties.values()) + picked.sum())


def solve_greedy(
    candidates: list[Candidate],
    orders: list[OrderState],
    penalties: dict[str, float],
) -> RoundResult:
    """Baseline: earliest deadline first, each order to the driver who delivers it soonest."""
    started = time.perf_counter()
    by_order: dict[str, list[Candidate]] = {}
    for candidate in candidates:
        if len(candidate.order_ids) != 1:
            raise ProjectError("the greedy baseline dispatches single orders")
        by_order.setdefault(candidate.order_ids[0], []).append(candidate)
    used_drivers: set[str] = set()
    chosen: list[Candidate] = []
    for order in sorted(orders, key=_order_key):
        options = [
            candidate
            for candidate in by_order.get(order.order_id, [])
            if candidate.driver.driver_id not in used_drivers
        ]
        if not options:
            continue
        pick = min(options, key=lambda item: (item.plan.drop_times[0], item.driver.driver_id))
        chosen.append(pick)
        used_drivers.add(pick.driver.driver_id)
    _check_selection(chosen)
    covered = {order_id for candidate in chosen for order_id in candidate.order_ids}
    objective = sum(candidate.cost for candidate in chosen) + sum(
        penalty for order_id, penalty in penalties.items() if order_id not in covered
    )
    return RoundResult(
        chosen=chosen,
        status="heuristic",
        objective=float(objective),
        solve_seconds=time.perf_counter() - started,
        variables=len(candidates),
        constraints=0,
        mip_gap=None,
        assignment_check_objective=None,
    )


def _check_selection(chosen: list[Candidate]) -> None:
    drivers = [candidate.driver.driver_id for candidate in chosen]
    if len(set(drivers)) != len(drivers):
        raise ProjectError("a dispatch round gave one driver two trips")
    orders = [order_id for candidate in chosen for order_id in candidate.order_ids]
    if len(set(orders)) != len(orders):
        raise ProjectError("a dispatch round placed one order on two trips")


def _order_key(order: OrderState) -> tuple:
    return (order.deadline, order.created, order.order_id)
