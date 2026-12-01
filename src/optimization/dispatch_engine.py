"""Rolling-horizon replay of one dispatch policy over one operating day.

The clock advances in fixed rounds. At each round the engine releases drivers
whose trip events have passed, starts and ends shifts, reveals orders that have
arrived, drops orders that can no longer meet their latest time, and solves
one dispatch round. Driver states move through the Phase 5 state model, so an
illegal transition raises instead of being recorded.

Times are deterministic. Readiness is the order time plus the Phase 3 pick
time, and travel is the network time. Picker queues, stochastic delays, and
store staging capacity are not modeled here. The discrete-event simulation of
those effects is Phase 7, so these results are a deterministic dispatch
replay, not a simulation of store operations.
"""

import math
import time
from dataclasses import dataclass, field

from optimization.dispatch_model import (
    Candidate,
    DriverView,
    OrderState,
    RoundSettings,
    build_candidates,
    deferral_penalties,
    solve_greedy,
    solve_milp,
    store_bundles,
)
from optimization.node_times import NodeTimes
from optimization.repositioning import choose_repositions, expected_store_orders
from simulation.driver_state_model import STRATEGY_RULES, Driver
from utils.exceptions import ProjectError

METHODS = {
    "greedy_single": {"solver": "greedy", "batching": False},
    "milp_single": {"solver": "milp", "batching": False},
    "milp_batch": {"solver": "milp", "batching": True},
}


@dataclass(frozen=True)
class RunSpec:
    run_id: str
    scenario: str
    strategy_id: str
    method: str
    repositioning: bool

    @property
    def batching(self) -> bool:
        return METHODS[self.method]["batching"]

    @property
    def solver(self) -> str:
        return METHODS[self.method]["solver"]


@dataclass(frozen=True)
class EngineSettings:
    epoch_minutes: float
    round_settings: RoundSettings
    time_limit_seconds: float
    mip_rel_gap: float
    reposition_weight: float
    reposition_horizon_minutes: float
    reposition_max_minutes: float
    rate_per_household_day: float
    households_by_store: dict
    hourly_weights: tuple
    store_nodes: dict
    location_nodes: dict
    reposition_every_rounds: int = 1


@dataclass
class DriverRuntime:
    driver: Driver
    node: object
    home_node: object
    busy_minutes: float = 0.0
    reposition_minutes: float = 0.0
    trip: dict | None = None
    ended: bool = False


@dataclass
class RunOutput:
    spec: RunSpec
    orders: list[OrderState]
    trips: list[dict] = field(default_factory=list)
    legs: list[dict] = field(default_factory=list)
    solver_rows: list[dict] = field(default_factory=list)
    drivers: list[DriverRuntime] = field(default_factory=list)
    runtime_seconds: float = 0.0


def run_dispatch(
    spec: RunSpec,
    orders: list[OrderState],
    drivers: list[Driver],
    driver_nodes: dict,
    home_nodes: dict,
    times: NodeTimes,
    settings: EngineSettings,
) -> RunOutput:
    """Replay one policy. ``orders`` are fresh copies that this call mutates."""
    if spec.method not in METHODS:
        raise ProjectError(f"unknown dispatch method {spec.method}")
    if spec.repositioning and not STRATEGY_RULES[spec.strategy_id]["repositions_when_idle"]:
        raise ProjectError(f"{spec.strategy_id} does not reposition")
    fleet = [driver for driver in drivers if driver.strategy_id == spec.strategy_id]
    if not fleet:
        raise ProjectError(f"no drivers for {spec.strategy_id}")
    started = time.perf_counter()
    runtime = [
        DriverRuntime(driver=driver, node=driver_nodes[driver.driver_id], home_node=home_nodes[driver.driver_id])
        for driver in sorted(fleet, key=lambda item: item.driver_id)
    ]
    output = RunOutput(spec=spec, orders=orders, drivers=runtime)
    shift_start = min(driver.shift_start_hour for driver in fleet) * 60.0
    shift_end = max(driver.shift_end_hour for driver in fleet) * 60.0
    pending: list[OrderState] = []
    upcoming = sorted(
        (order for order in orders if order.status == "not_arrived"),
        key=lambda order: (order.created, order.order_id),
    )
    end_time = max([24 * 60.0, shift_end] + [order.latest for order in upcoming])
    trip_number = 0
    step = 0
    while True:
        now = round(step * settings.epoch_minutes, 6)
        if now > end_time + 1e-9:
            break
        _advance_drivers(runtime, now, times)
        _shift_changes(runtime, now)
        while upcoming and upcoming[0].created <= now + 1e-9:
            order = upcoming.pop(0)
            order.status = "pending"
            pending.append(order)
        pending = _expire(pending, now, times, shift_start, shift_end)
        available = [
            item for item in runtime
            if item.driver.state == "available" and now < item.driver.shift_end_hour * 60.0 - 1e-9
        ]
        chosen: list[Candidate] = []
        if available and pending:
            views = [_view(position, item) for position, item in enumerate(available)]
            horizon = now + settings.round_settings.lookahead_minutes + _max_reach(times, views, settings.store_nodes)
            ready_orders = [order for order in pending if order.ready <= horizon + 1e-9]
            if ready_orders:
                backlog: dict[str, int] = {}
                for order in pending:
                    backlog[order.store_id] = backlog.get(order.store_id, 0) + 1
                bundles = store_bundles(ready_orders, settings.round_settings, spec.batching)
                candidates = build_candidates(
                    times, views, bundles, now, settings.round_settings, settings.store_nodes
                )
                covered = {order_id for candidate in candidates for order_id in candidate.order_ids}
                model_orders = [order for order in ready_orders if order.order_id in covered]
                if model_orders:
                    penalties = deferral_penalties(
                        model_orders, backlog, settings.round_settings, now, settings.epoch_minutes, times
                    )
                    if spec.solver == "greedy":
                        result = solve_greedy(candidates, model_orders, penalties)
                    else:
                        result = solve_milp(
                            candidates,
                            model_orders,
                            views,
                            penalties,
                            time_limit_seconds=settings.time_limit_seconds,
                            mip_rel_gap=settings.mip_rel_gap,
                            check_assignment=not spec.batching,
                        )
                    output.solver_rows.append(_solver_row(spec, now, result, views, model_orders, candidates))
                    chosen = result.chosen
        dispatched_ids = set()
        for candidate in chosen:
            trip_number += 1
            _apply_trip(output, runtime, candidate, now, trip_number, times)
            dispatched_ids.update(candidate.order_ids)
        if dispatched_ids:
            pending = [order for order in pending if order.order_id not in dispatched_ids]
        if spec.repositioning:
            trip_number = _reposition(output, runtime, chosen, now, trip_number, times, settings)
        step += 1
    for order in pending:
        order.status = "unserved"
        order.unserved_reason = "end_of_operating_day"
    for order in upcoming:
        order.status = "unserved"
        order.unserved_reason = "end_of_operating_day"
    for item in runtime:
        if item.trip is not None:
            raise ProjectError(f"{item.driver.driver_id} still had a trip after the operating day")
        if item.driver.state == "available":
            item.driver = item.driver.end_shift()
    output.runtime_seconds = time.perf_counter() - started
    return output


def _view(position: int, item: DriverRuntime) -> DriverView:
    driver = item.driver
    return DriverView(
        index=position,
        driver_id=driver.driver_id,
        strategy_id=driver.strategy_id,
        node=item.node,
        home_node=item.home_node,
        returns_home=STRATEGY_RULES[driver.strategy_id]["returns_to_home_after_delivery"],
        eligible_store_ids=frozenset(driver.eligible_store_ids),
        zone_id=driver.zone_id,
        shift_end_minute=driver.shift_end_hour * 60.0,
        busy_minutes=item.busy_minutes,
    )


def _max_reach(times: NodeTimes, views: list[DriverView], store_nodes: dict) -> float:
    reach = 0.0
    for view in views:
        for store_id in view.eligible_store_ids:
            travel = times.time(view.node, store_nodes[store_id])
            if math.isfinite(travel):
                reach = max(reach, travel)
    return reach


def _expire(pending: list[OrderState], now: float, times: NodeTimes, shift_start: float, shift_end: float) -> list[OrderState]:
    kept = []
    for order in pending:
        earliest = max(now, order.ready) + times.time(order.store_node, order.household_node)
        if earliest <= order.latest + 1e-9:
            kept.append(order)
            continue
        order.status = "unserved"
        if order.created >= shift_end or order.latest <= shift_start:
            order.unserved_reason = "outside_driver_shifts"
        elif now >= shift_end:
            order.unserved_reason = "driver_shifts_ended"
        else:
            order.unserved_reason = "deadline_passed"
    return kept


def _shift_changes(runtime: list[DriverRuntime], now: float) -> None:
    for item in runtime:
        driver = item.driver
        start = driver.shift_start_hour * 60.0
        end = driver.shift_end_hour * 60.0
        if driver.state == "off_shift" and not item.ended and start - 1e-9 <= now < end - 1e-9:
            item.driver = driver.start_shift(int(now // 60))
        elif driver.state == "available" and now >= end - 1e-9:
            item.driver = driver.end_shift()
            item.ended = True


def _advance_drivers(runtime: list[DriverRuntime], now: float, times: NodeTimes) -> None:
    for item in runtime:
        trip = item.trip
        if trip is None:
            continue
        if trip["trip_type"] == "reposition":
            if now + 1e-9 >= trip["finish_minute"]:
                lat, lon = times.latlon(trip["end_node"])
                item.driver = item.driver.complete_reposition(lat, lon)
                item.node = trip["end_node"]
                item.trip = None
            continue
        if item.driver.state == "assigned" and now + 1e-9 >= trip["arrive_store_minute"]:
            item.driver = item.driver.mark_waiting()
        if item.driver.state == "waiting_for_order_readiness" and now + 1e-9 >= trip["pickup_minute"]:
            item.driver = item.driver.begin_delivery()
        if item.driver.state == "delivering" and now + 1e-9 >= trip["last_drop_minute"]:
            lat, lon = times.latlon(trip["last_drop_node"])
            item.driver = item.driver.complete_delivery(lat, lon)
            if item.driver.state == "available":
                item.node = trip["last_drop_node"]
                item.trip = None
                continue
        if item.driver.state == "returning" and now + 1e-9 >= trip["finish_minute"]:
            item.driver = item.driver.complete_return()
            item.node = trip["end_node"]
            item.trip = None


def _apply_trip(output: RunOutput, runtime: list[DriverRuntime], candidate: Candidate, now: float, number: int, times: NodeTimes) -> None:
    spec = output.spec
    item = next(entry for entry in runtime if entry.driver.driver_id == candidate.driver.driver_id)
    item.driver = item.driver.assign_batch(candidate.order_ids, candidate.store_id, int(now // 60))
    trip_id = f"{spec.run_id}-T{number:05d}"
    plan = candidate.plan
    last_node = plan.sequence[-1].node
    end_node = item.home_node if candidate.driver.returns_home else last_node
    trip = {
        "run_id": spec.run_id,
        "trip_id": trip_id,
        "driver_id": candidate.driver.driver_id,
        "strategy_id": spec.strategy_id,
        "trip_type": "delivery",
        "store_id": candidate.store_id,
        "order_ids": ";".join(stop.order_id for stop in plan.sequence),
        "batch_size": len(candidate.order_ids),
        "start_minute": now,
        "start_node": item.node,
        "arrive_store_minute": candidate.arrive_store,
        "pickup_minute": candidate.pickup,
        "wait_minutes": candidate.wait,
        "last_drop_minute": plan.last_drop,
        "last_drop_node": last_node,
        "finish_minute": plan.finish,
        "end_node": end_node,
        "to_store_minutes": candidate.arrive_store - now,
        "route_minutes": plan.route_minutes,
        "return_minutes": plan.return_minutes,
        "driver_minutes": candidate.driver_minutes,
        "lateness_minutes": plan.lateness_minutes,
        "trip_cost_minutes": candidate.cost,
        "reposition_target_id": "",
        "expected_saving_minutes": "",
    }
    output.trips.append(trip)
    item.trip = trip
    item.busy_minutes += candidate.driver_minutes
    _leg(output, trip_id, 0, "to_store", item.node, candidate.store_node, "", now, candidate.arrive_store, times)
    position = candidate.store_node
    clock = candidate.pickup
    for index, (stop, drop_time) in enumerate(zip(plan.sequence, plan.drop_times, strict=True), start=1):
        _leg(output, trip_id, index, "delivery", position, stop.node, stop.order_id, clock, drop_time, times)
        position = stop.node
        clock = drop_time
    if candidate.driver.returns_home:
        _leg(output, trip_id, len(plan.sequence) + 1, "return", position, end_node, "", clock, plan.finish, times)
    by_id = {order.order_id: order for order in output.orders}
    for stop, drop_time in zip(plan.sequence, plan.drop_times, strict=True):
        order = by_id[stop.order_id]
        order.status = "delivered"
        order.trip_id = trip_id
        order.driver_id = candidate.driver.driver_id
        order.dispatch_time = now
        order.pickup_time = candidate.pickup
        order.delivered_time = drop_time
        order.batch_size = len(candidate.order_ids)


def _reposition(output, runtime, chosen, now, number, times, settings) -> int:
    taken = {candidate.driver.driver_id for candidate in chosen}
    idle_items = [
        item for item in runtime
        if item.driver.state == "available"
        and item.driver.driver_id not in taken
        and now < item.driver.shift_end_hour * 60.0 - 1e-9
    ]
    if not idle_items:
        return number
    expected = expected_store_orders(
        now,
        settings.reposition_horizon_minutes,
        settings.rate_per_household_day,
        settings.households_by_store,
        settings.hourly_weights,
    )
    idle = [
        {
            "driver_id": item.driver.driver_id,
            "node": item.node,
            "candidates": {
                location_id: settings.location_nodes[location_id]
                for location_id in item.driver.reposition_location_ids
                if location_id in settings.location_nodes
            },
            "eligible_store_ids": set(item.driver.eligible_store_ids),
            "shift_end_minute": item.driver.shift_end_hour * 60.0,
        }
        for item in idle_items
    ]
    decisions = choose_repositions(
        times,
        idle,
        expected,
        settings.store_nodes,
        reposition_weight=settings.reposition_weight,
        max_minutes=settings.reposition_max_minutes,
        now=now,
    )
    for decision in decisions:
        item = next(entry for entry in runtime if entry.driver.driver_id == decision.driver_id)
        item.driver = item.driver.begin_reposition(decision.target_id)
        number += 1
        trip_id = f"{output.spec.run_id}-T{number:05d}"
        finish = now + decision.travel_minutes
        trip = {
            "run_id": output.spec.run_id,
            "trip_id": trip_id,
            "driver_id": decision.driver_id,
            "strategy_id": output.spec.strategy_id,
            "trip_type": "reposition",
            "store_id": "",
            "order_ids": "",
            "batch_size": 0,
            "start_minute": now,
            "start_node": item.node,
            "arrive_store_minute": "",
            "pickup_minute": "",
            "wait_minutes": 0.0,
            "last_drop_minute": "",
            "last_drop_node": "",
            "finish_minute": finish,
            "end_node": decision.target_node,
            "to_store_minutes": "",
            "route_minutes": decision.travel_minutes,
            "return_minutes": 0.0,
            "driver_minutes": decision.travel_minutes,
            "lateness_minutes": 0.0,
            "trip_cost_minutes": settings.reposition_weight * decision.travel_minutes,
            "reposition_target_id": decision.target_id,
            "expected_saving_minutes": (
                round(decision.expected_saving, 4) if math.isfinite(decision.expected_saving) else "current_node_cannot_reach_a_store"
            ),
        }
        output.trips.append(trip)
        item.trip = trip
        item.reposition_minutes += decision.travel_minutes
        _leg(output, trip_id, 0, "reposition", item.node, decision.target_node, "", now, finish, times)
    return number


def _leg(output, trip_id, index, leg_type, origin, destination, order_id, depart, arrive, times: NodeTimes) -> None:
    path = times.path(origin, destination)
    output.legs.append(
        {
            "run_id": output.spec.run_id,
            "trip_id": trip_id,
            "leg_index": index,
            "leg_type": leg_type,
            "order_id": order_id,
            "from_node": origin,
            "to_node": destination,
            "depart_minute": round(depart, 4),
            "arrive_minute": round(arrive, 4),
            "travel_minutes": round(times.time(origin, destination), 4),
            "path_node_ids": ";".join(str(node) for node in path),
        }
    )


def _solver_row(spec, now, result, views, model_orders, candidates) -> dict:
    gap = None
    if result.assignment_check_objective is not None:
        gap = abs(result.assignment_check_objective - result.objective)
    return {
        "run_id": spec.run_id,
        "round_minute": now,
        "solver": "scipy_milp_highs" if spec.solver == "milp" else "greedy_earliest_deadline",
        "status": result.status,
        "objective_minutes": round(result.objective, 6),
        "solve_seconds": round(result.solve_seconds, 6),
        "available_drivers": len(views),
        "orders_in_model": len(model_orders),
        "candidate_trips": len(candidates),
        "variables": result.variables,
        "constraints": result.constraints,
        "mip_gap": "" if result.mip_gap is None else result.mip_gap,
        "hungarian_check_gap": "" if gap is None else round(gap, 9),
        "trips_dispatched": len(result.chosen),
        "orders_dispatched": sum(len(candidate.order_ids) for candidate in result.chosen),
    }
