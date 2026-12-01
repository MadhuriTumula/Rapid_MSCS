"""Discrete-event simulation of order fulfillment and delivery with SimPy.

Each order is a process: arrival, store assignment, a queue for a picker,
picking, packing, and a wait for a staging slot. A picker holds the order
until a slot is free, so a full staging area slows picking. Each store has
``pickers_per_store`` pickers who work only during picker hours, and
``staging_slots_per_store`` slots. Both are SimPy resources, so their
capacity cannot be exceeded.

A dispatcher process runs every round. It sees only what a dispatcher would
know: orders being picked or packed have an estimated ready time from the
Phase 3 pick estimate and the mean pack time, and staged orders are ready.
It solves the Phase 6 round model with those estimates. A driver then
travels to the store, collects each order on the trip as soon as it is
staged, which frees its slot, leaves once the whole trip is collected, drops
the orders in the planned sequence, and returns or stays at the last
customer under the strategy rule. Idle dynamic drivers may reposition by the
Phase 6 rule. Every driver change goes through the Phase 5 state machine.

Pick and pack durations are drawn before the run and are not visible to the
dispatcher. Travel uses the network times passed in, which the runner scales
only when a traffic multiplier is configured. Outputs are simulation estimates.
"""

import math
import time
from dataclasses import dataclass, field

import simpy

from optimization.dispatch_engine import METHODS, EngineSettings, _max_reach
from optimization.dispatch_model import (
    DriverView,
    OrderState,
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
from utils.simulation_config import StoreOperations

ORDER_SEQUENCE = (
    "order_arrival",
    "store_assigned",
    "pick_queued",
    "pick_started",
    "pick_completed",
    "pack_started",
    "pack_completed",
    "staged",
    "collected",
    "delivered",
)
UNSERVED_REASONS = (
    "no_store_assignment",
    "no_return_path_from_household",
    "outside_store_hours",
    "store_closed_before_picking",
    "deadline_passed",
    "driver_shifts_ended",
    "simulation_period_ended",
)
DRIVER_TRANSITIONS = {
    ("off_shift", "available"),
    ("available", "off_shift"),
    ("available", "assigned"),
    ("assigned", "waiting_for_order_readiness"),
    ("waiting_for_order_readiness", "delivering"),
    ("delivering", "returning"),
    ("delivering", "available"),
    ("returning", "available"),
    ("available", "repositioning"),
    ("repositioning", "available"),
}
BUSY_STATES = ("assigned", "waiting_for_order_readiness", "delivering", "returning", "repositioning")


@dataclass
class SimOrder:
    state: OrderState
    estimated_pick: float
    pick_minutes: float
    pack_minutes: float
    phase: str = "not_arrived"
    dispatched: bool = False
    times: dict = field(default_factory=dict)
    reason: str = ""
    trip_id: str = ""
    driver_id: str = ""
    batch_size: int = 0
    staging_request: object = None
    staged_event: object = None
    cancel_event: object = None
    cancel_reason: str = ""


@dataclass(frozen=True)
class SimSpec:
    run_id: str
    scenario: str
    strategy_id: str
    replication: int
    method: str
    order_source: str
    order_seed: str
    duration_seed: str


@dataclass(frozen=True)
class SimSettings:
    engine: EngineSettings
    store_operations: StoreOperations
    start_minute: float
    end_minute: float
    sla_minutes: float


@dataclass
class DriverRecord:
    driver: Driver
    node: object
    home_node: object
    shift_start: float
    shift_end: float
    busy_minutes: float = 0.0
    shift_over: bool = False
    ended_at: float | None = None
    started_at: float | None = None
    states: list = field(default_factory=list)
    trips: int = 0
    orders: int = 0
    wait_minutes: float = 0.0
    reposition_minutes: float = 0.0
    to_store_miles: float = 0.0
    delivery_miles: float = 0.0
    return_miles: float = 0.0
    reposition_miles: float = 0.0

    @property
    def miles(self) -> float:
        return self.to_store_miles + self.delivery_miles + self.return_miles + self.reposition_miles


@dataclass
class StoreRecord:
    store_id: str
    pickers: object
    staging: object
    closed: object
    orders_assigned: int = 0
    orders_picked: int = 0
    picker_busy_minutes: float = 0.0
    picker_minutes_after_close: float = 0.0
    staging_blocked_minutes: float = 0.0
    max_pick_queue: int = 0
    max_staged: int = 0
    staged_now: int = 0


@dataclass
class SimOutput:
    spec: SimSpec
    settings: SimSettings
    orders: list
    events: list
    drivers: list
    stores: dict
    rounds: int = 0
    rounds_optimal: int = 0
    rounds_not_optimal: int = 0
    solver_seconds: float = 0.0
    trips: int = 0
    batched_trips: int = 0
    reposition_trips: int = 0
    runtime_seconds: float = 0.0


class FulfillmentSimulation:
    """One strategy, one scenario, one replication."""

    def __init__(self, spec, orders, drivers, driver_nodes, home_nodes, times: NodeTimes, settings: SimSettings):
        if spec.method not in METHODS:
            raise ProjectError(f"unknown dispatch method {spec.method}")
        self.spec = spec
        self.settings = settings
        self.times = times
        self.env = simpy.Environment(initial_time=settings.start_minute)
        self.orders = orders
        self.events: list[dict] = []
        ops = settings.store_operations
        self.open_minute = max(ops.picker_start_hour * 60.0, settings.start_minute)
        self.close_minute = min(ops.picker_end_hour * 60.0, settings.end_minute)
        self.stores = {
            store_id: StoreRecord(
                store_id=store_id,
                pickers=simpy.Resource(self.env, capacity=ops.pickers_per_store),
                staging=simpy.Resource(self.env, capacity=ops.staging_slots_per_store),
                closed=self.env.event(),
            )
            for store_id in settings.engine.store_nodes
        }
        fleet = sorted((driver for driver in drivers if driver.strategy_id == spec.strategy_id), key=lambda item: item.driver_id)
        if not fleet:
            raise ProjectError(f"no drivers for {spec.strategy_id}")
        self.drivers = [
            DriverRecord(
                driver=driver,
                node=driver_nodes[driver.driver_id],
                home_node=home_nodes[driver.driver_id],
                shift_start=max(driver.shift_start_hour * 60.0, settings.start_minute),
                shift_end=min(driver.shift_end_hour * 60.0, settings.end_minute),
            )
            for driver in fleet
        ]
        self.last_shift_end = max(record.shift_end for record in self.drivers)
        self.repositions = STRATEGY_RULES[spec.strategy_id]["repositions_when_idle"]
        self.period_end = self.env.event()
        self.ended = False
        self.trip_number = 0
        self.dispatch_round_number = 0
        self.output = SimOutput(spec, settings, orders, self.events, self.drivers, self.stores)

    def run(self) -> SimOutput:
        started = time.perf_counter()
        for record in self.drivers:
            record.states.append((self.env.now, record.driver.state))
            self.env.process(self._shift(record))
        for store in self.stores.values():
            self.env.process(self._store_close(store))
        self.env.process(self._order_source())
        self.env.process(self._dispatcher())
        self.env.run()
        for order in self.orders:
            if order.phase not in {"delivered", "unserved"}:
                raise ProjectError(f"{order.state.order_id} ended the simulation in phase {order.phase}")
        for record in self.drivers:
            if record.driver.state != "off_shift":
                raise ProjectError(f"{record.driver.driver_id} ended the simulation in state {record.driver.state}")
        self.output.runtime_seconds = time.perf_counter() - started
        return self.output

    def _travel(self, origin, destination) -> float:
        return self.times.time(origin, destination)

    def _log(self, event, *, order=None, driver=None, store_id="", trip_id="", detail=""):
        self.events.append(
            {
                "run_id": self.spec.run_id,
                "sequence": len(self.events) + 1,
                "minute": round(float(self.env.now), 4),
                "entity_type": "order" if order is not None else ("driver" if driver is not None else "store"),
                "event": event,
                "order_id": order.state.order_id if order is not None else "",
                "driver_id": driver.driver.driver_id if driver is not None else "",
                "store_id": store_id or (order.state.store_id if order is not None else ""),
                "trip_id": trip_id,
                "driver_state": driver.driver.state if driver is not None else "",
                "detail": detail,
            }
        )
        if order is not None:
            order.times.setdefault(event, float(self.env.now))

    def _set_driver(self, record: DriverRecord, driver: Driver, event: str, trip_id: str = "", detail: str = "") -> None:
        record.driver = driver
        record.states.append((self.env.now, driver.state))
        self._log(event, driver=record, trip_id=trip_id, detail=detail)

    def _unserved(self, order: SimOrder, reason: str) -> None:
        order.phase = "unserved"
        order.reason = reason
        self._log("unserved", order=order, detail=reason)

    def _order_source(self):
        for order in sorted(self.orders, key=lambda item: (item.state.created, item.state.order_id)):
            wait = order.state.created - self.env.now
            if wait > 0:
                yield self.env.timeout(wait)
            self.env.process(self._order(order))

    def _order(self, order: SimOrder):
        ops = self.settings.store_operations
        state = order.state
        order.phase = "arrived"
        self._log("order_arrival", order=order)
        if state.unserved_reason:
            self._unserved(order, state.unserved_reason)
            return
        store = self.stores[state.store_id]
        store.orders_assigned += 1
        self._log("store_assigned", order=order)
        leg = self._travel(state.store_node, state.household_node)
        earliest = max(self.env.now, self.open_minute) + order.estimated_pick + ops.pack_minutes_mean + leg
        if self.env.now >= self.close_minute - 1e-9 or earliest > state.latest + 1e-9:
            self._unserved(order, "outside_store_hours")
            return
        order.phase = "queued"
        order.cancel_event = self.env.event()
        order.staged_event = self.env.event()
        self._log("pick_queued", order=order)
        if self.env.now < self.open_minute:
            yield self.env.timeout(self.open_minute - self.env.now)
        request = store.pickers.request()
        store.max_pick_queue = max(store.max_pick_queue, len(store.pickers.queue))
        result = yield request | order.cancel_event | store.closed | self.period_end
        if request not in result:
            if request.triggered:
                store.pickers.release(request)
            else:
                request.cancel()
            if order.cancel_event in result:
                reason = order.cancel_reason
            elif store.closed in result:
                reason = "store_closed_before_picking"
            else:
                reason = "simulation_period_ended"
            self._unserved(order, reason)
            return
        busy_start = self.env.now
        order.phase = "picking"
        self._log("pick_started", order=order)
        yield self.env.timeout(order.pick_minutes)
        self._log("pick_completed", order=order)
        order.phase = "packing"
        self._log("pack_started", order=order)
        yield self.env.timeout(order.pack_minutes)
        self._log("pack_completed", order=order)
        order.phase = "awaiting_staging"
        blocked_start = self.env.now
        slot = store.staging.request()
        yield slot
        store.staging_blocked_minutes += self.env.now - blocked_start
        order.staging_request = slot
        store.staged_now += 1
        store.max_staged = max(store.max_staged, store.staged_now)
        order.phase = "staged"
        self._log("staged", order=order)
        store.pickers.release(request)
        inside = max(0.0, min(self.env.now, self.close_minute) - max(busy_start, self.open_minute))
        store.picker_busy_minutes += inside
        store.picker_minutes_after_close += (self.env.now - busy_start) - inside
        store.orders_picked += 1
        order.staged_event.succeed()
        if self.ended and not order.dispatched:
            self._release_slot(order)
            self._unserved(order, "simulation_period_ended")

    def _release_slot(self, order: SimOrder) -> None:
        store = self.stores[order.state.store_id]
        store.staging.release(order.staging_request)
        order.staging_request = None
        store.staged_now -= 1

    def _store_close(self, store: StoreRecord):
        if self.close_minute > self.env.now:
            yield self.env.timeout(self.close_minute - self.env.now)
        store.closed.succeed()
        self._log("store_closed", store_id=store.store_id)

    def _shift(self, record: DriverRecord):
        if record.shift_start >= record.shift_end:
            record.shift_over = True
            return
        if record.shift_start > self.env.now:
            yield self.env.timeout(record.shift_start - self.env.now)
        record.started_at = self.env.now
        self._set_driver(record, record.driver.start_shift(int(self.env.now // 60)), "shift_started")
        yield self.env.timeout(record.shift_end - self.env.now)
        record.shift_over = True
        if record.driver.state == "available":
            self._end_shift(record)

    def _end_shift(self, record: DriverRecord) -> None:
        record.ended_at = self.env.now
        overtime = max(0.0, self.env.now - record.shift_end)
        self._set_driver(record, record.driver.end_shift(), "shift_completed", detail=f"overtime_minutes={overtime:.4f}")

    def _estimated_ready(self, order: SimOrder) -> float:
        ops = self.settings.store_operations
        now = self.env.now
        if order.phase == "picking":
            return max(now, order.times["pick_started"] + order.estimated_pick + ops.pack_minutes_mean)
        if order.phase == "packing":
            return max(now, order.times["pack_started"] + ops.pack_minutes_mean)
        if order.phase in {"awaiting_staging", "staged"}:
            return now
        return max(now, self.open_minute) + order.estimated_pick + ops.pack_minutes_mean

    def _expire(self) -> None:
        for order in self.orders:
            if order.dispatched or order.phase not in {"queued", "staged"}:
                continue
            state = order.state
            leg = self._travel(state.store_node, state.household_node)
            if self._estimated_ready(order) + leg <= state.latest + 1e-9:
                continue
            reason = "driver_shifts_ended" if self.env.now >= self.last_shift_end - 1e-9 else "deadline_passed"
            if order.phase == "queued":
                if not order.cancel_event.triggered:
                    order.cancel_reason = reason
                    order.cancel_event.succeed()
            else:
                self._release_slot(order)
                self._unserved(order, reason)

    def _dispatcher(self):
        engine = self.settings.engine
        while self.env.now < self.settings.end_minute - 1e-9:
            self._expire()
            chosen = self._dispatch_round(engine)
            if _reposition_this_round(self.repositions, self.dispatch_round_number, engine.reposition_every_rounds):
                self._reposition(chosen, engine)
            self.dispatch_round_number += 1
            step = min(engine.epoch_minutes, self.settings.end_minute - self.env.now)
            yield self.env.timeout(step)
        self.ended = True
        self.period_end.succeed()
        for order in self.orders:
            if order.phase == "staged" and not order.dispatched:
                self._release_slot(order)
                self._unserved(order, "simulation_period_ended")

    def _views(self) -> list:
        views = []
        for record in self.drivers:
            if record.driver.state != "available" or record.shift_over or self.env.now >= record.shift_end - 1e-9:
                continue
            driver = record.driver
            views.append(
                DriverView(
                    index=len(views),
                    driver_id=driver.driver_id,
                    strategy_id=driver.strategy_id,
                    node=record.node,
                    home_node=record.home_node,
                    returns_home=STRATEGY_RULES[driver.strategy_id]["returns_to_home_after_delivery"],
                    eligible_store_ids=frozenset(driver.eligible_store_ids),
                    zone_id=driver.zone_id,
                    shift_end_minute=record.shift_end,
                    busy_minutes=record.busy_minutes,
                )
            )
        return views

    def _dispatch_round(self, engine: EngineSettings) -> list:
        views = self._views()
        if not views:
            return []
        now = self.env.now
        open_orders = [
            order for order in self.orders
            if not order.dispatched and order.phase in {"picking", "packing", "awaiting_staging", "staged"}
        ]
        if not open_orders:
            return []
        horizon = now + engine.round_settings.lookahead_minutes + _max_reach(self.times, views, engine.store_nodes)
        by_id = {}
        for order in open_orders:
            order.state.ready = self._estimated_ready(order)
            if order.state.ready <= horizon + 1e-9:
                by_id[order.state.order_id] = order
        if not by_id:
            return []
        backlog: dict[str, int] = {}
        for order in self.orders:
            if not order.dispatched and order.phase in {"queued", "picking", "packing", "awaiting_staging", "staged"}:
                backlog[order.state.store_id] = backlog.get(order.state.store_id, 0) + 1
        states = [order.state for order in by_id.values()]
        bundles = store_bundles(states, engine.round_settings, METHODS[self.spec.method]["batching"])
        candidates = build_candidates(self.times, views, bundles, now, engine.round_settings, engine.store_nodes)
        covered = {order_id for candidate in candidates for order_id in candidate.order_ids}
        model_orders = [state for state in states if state.order_id in covered]
        if not model_orders:
            return []
        penalties = deferral_penalties(model_orders, backlog, engine.round_settings, now, engine.epoch_minutes, self.times)
        if METHODS[self.spec.method]["solver"] == "greedy":
            result = solve_greedy(candidates, model_orders, penalties)
        else:
            result = solve_milp(
                candidates,
                model_orders,
                views,
                penalties,
                time_limit_seconds=engine.time_limit_seconds,
                mip_rel_gap=engine.mip_rel_gap,
                check_assignment=False,
            )
            if result.status == "optimal":
                self.output.rounds_optimal += 1
            else:
                self.output.rounds_not_optimal += 1
        self.output.rounds += 1
        self.output.solver_seconds += result.solve_seconds
        records = {record.driver.driver_id: record for record in self.drivers}
        for candidate in result.chosen:
            orders = [by_id[order_id] for order_id in candidate.order_ids]
            for order in orders:
                order.dispatched = True
            self.env.process(self._trip(records[candidate.driver.driver_id], candidate, orders))
        return result.chosen

    def _trip(self, record: DriverRecord, candidate, orders: list):
        self.trip_number += 1
        trip_id = f"{self.spec.run_id}-T{self.trip_number:05d}"
        self.output.trips += 1
        if len(orders) > 1:
            self.output.batched_trips += 1
        start = self.env.now
        ids = tuple(order.state.order_id for order in orders)
        self._set_driver(
            record,
            record.driver.assign_batch(ids, candidate.store_id, int(self.env.now // 60)),
            "driver_assigned",
            trip_id,
            detail=";".join(ids),
        )
        for order in orders:
            order.trip_id = trip_id
            order.driver_id = record.driver.driver_id
            order.batch_size = len(orders)
            self._log("dispatched", order=order, trip_id=trip_id, detail=record.driver.driver_id)
        travel = self._travel(record.node, candidate.store_node)
        record.to_store_miles += self.times.miles(record.node, candidate.store_node)
        yield self.env.timeout(travel)
        record.node = candidate.store_node
        self._set_driver(record, record.driver.mark_waiting(), "driver_arrived_store", trip_id)
        arrived = self.env.now
        remaining = list(orders)
        while remaining:
            for order in [item for item in remaining if item.phase == "staged"]:
                self._release_slot(order)
                order.phase = "collected"
                self._log("collected", order=order, trip_id=trip_id)
            remaining = [item for item in remaining if item.phase != "collected"]
            if remaining:
                if any(item.phase in {"delivered", "unserved", "queued"} for item in remaining):
                    raise ProjectError(f"{trip_id} waits for an order that cannot be staged")
                yield self.env.any_of([item.staged_event for item in remaining])
        record.wait_minutes += self.env.now - arrived
        self._set_driver(record, record.driver.begin_delivery(), "driver_departed_store", trip_id)
        by_id = {order.state.order_id: order for order in orders}
        position = candidate.store_node
        for stop in candidate.plan.sequence:
            record.delivery_miles += self.times.miles(position, stop.node)
            yield self.env.timeout(self._travel(position, stop.node))
            position = stop.node
            order = by_id[stop.order_id]
            order.phase = "delivered"
            self._log("delivered", order=order, trip_id=trip_id)
        lat, lon = self.times.latlon(position)
        self._set_driver(record, record.driver.complete_delivery(lat, lon), "driver_last_drop", trip_id)
        record.node = position
        if record.driver.state == "returning":
            record.return_miles += self.times.miles(position, record.home_node)
            yield self.env.timeout(self._travel(position, record.home_node))
            record.node = record.home_node
            self._set_driver(record, record.driver.complete_return(), "driver_returned", trip_id)
        record.trips += 1
        record.orders += len(orders)
        record.busy_minutes += self.env.now - start
        if record.shift_over:
            self._end_shift(record)

    def _reposition(self, chosen: list, engine: EngineSettings) -> None:
        taken = {candidate.driver.driver_id for candidate in chosen}
        idle_records = [
            record for record in self.drivers
            if record.driver.state == "available"
            and record.driver.driver_id not in taken
            and not record.shift_over
            and self.env.now < record.shift_end - 1e-9
        ]
        if not idle_records:
            return
        expected = expected_store_orders(
            self.env.now,
            engine.reposition_horizon_minutes,
            engine.rate_per_household_day,
            engine.households_by_store,
            engine.hourly_weights,
        )
        idle = [
            {
                "driver_id": record.driver.driver_id,
                "node": record.node,
                "candidates": {
                    location_id: engine.location_nodes[location_id]
                    for location_id in record.driver.reposition_location_ids
                    if location_id in engine.location_nodes
                },
                "eligible_store_ids": set(record.driver.eligible_store_ids),
                "shift_end_minute": record.shift_end,
            }
            for record in idle_records
        ]
        decisions = choose_repositions(
            self.times,
            idle,
            expected,
            engine.store_nodes,
            reposition_weight=engine.reposition_weight,
            max_minutes=engine.reposition_max_minutes,
            now=self.env.now,
        )
        records = {record.driver.driver_id: record for record in idle_records}
        for decision in decisions:
            self.env.process(self._move(records[decision.driver_id], decision))

    def _move(self, record: DriverRecord, decision):
        self.output.reposition_trips += 1
        self._set_driver(
            record, record.driver.begin_reposition(decision.target_id), "reposition_started", detail=decision.target_id
        )
        start = self.env.now
        record.reposition_miles += self.times.miles(record.node, decision.target_node)
        yield self.env.timeout(self._travel(record.node, decision.target_node))
        record.node = decision.target_node
        lat, lon = self.times.latlon(decision.target_node)
        self._set_driver(record, record.driver.complete_reposition(lat, lon), "reposition_completed", detail=decision.target_id)
        record.reposition_minutes += self.env.now - start
        record.busy_minutes += self.env.now - start
        if record.shift_over:
            self._end_shift(record)


def _reposition_this_round(repositions: bool, round_index: int, every_rounds: int) -> bool:
    """Idle repositioning is considered on round 0 and every ``every_rounds`` rounds after that."""
    return bool(repositions) and every_rounds > 0 and round_index % every_rounds == 0


def simulate(spec, orders, drivers, driver_nodes, home_nodes, times, settings) -> SimOutput:
    return FulfillmentSimulation(spec, orders, drivers, driver_nodes, home_nodes, times, settings).run()


def driver_state_minutes(record: DriverRecord, until: float) -> dict[str, float]:
    """Minutes in each state from the first log entry to ``until``."""
    totals: dict[str, float] = {}
    for (start, state), (end, _next) in zip(record.states, record.states[1:] + [(until, None)], strict=True):
        totals[state] = totals.get(state, 0.0) + max(0.0, end - start)
    return totals


def check_simulation(output: SimOutput, max_batch_orders: int) -> list[str]:
    """Rebuild order sequences, driver transitions, and resource use from the event log."""
    problems: list[str] = []
    ops = output.settings.store_operations
    by_order: dict[str, list[dict]] = {}
    by_driver: dict[str, list[dict]] = {}
    for event in output.events:
        if event["entity_type"] == "order":
            by_order.setdefault(event["order_id"], []).append(event)
        elif event["entity_type"] == "driver":
            by_driver.setdefault(event["driver_id"], []).append(event)
    previous_minute = -math.inf
    for event in output.events:
        if event["minute"] < previous_minute - 1e-6:
            problems.append(f"event {event['sequence']} goes back in time")
        previous_minute = event["minute"]
    rank = {name: position for position, name in enumerate(ORDER_SEQUENCE)}
    for order in output.orders:
        events = by_order.get(order.state.order_id, [])
        names = [event["event"] for event in events]
        terminal = [name for name in names if name in {"delivered", "unserved"}]
        if len(terminal) != 1 or names[-1] != terminal[0]:
            problems.append(f"{order.state.order_id} does not end with exactly one delivered or unserved event")
            continue
        if names[0] != "order_arrival":
            problems.append(f"{order.state.order_id} does not start with its arrival")
        lifecycle = [name for name in names if name in rank]
        if names[-1] == "delivered" and lifecycle != list(ORDER_SEQUENCE):
            problems.append(f"{order.state.order_id} was delivered with events {lifecycle}")
        if any(rank[a] >= rank[b] for a, b in zip(lifecycle, lifecycle[1:])):
            problems.append(f"{order.state.order_id} has events out of order: {lifecycle}")
        if "dispatched" in names:
            position = names.index("dispatched")
            if "collected" in names and names.index("collected") < position:
                problems.append(f"{order.state.order_id} was collected before dispatch")
            if names.index("pick_started") > position:
                problems.append(f"{order.state.order_id} was dispatched before picking started")
        if names[-1] == "delivered" and "dispatched" not in names:
            problems.append(f"{order.state.order_id} was delivered without dispatch")
        minutes = [event["minute"] for event in events]
        if any(b < a - 1e-6 for a, b in zip(minutes, minutes[1:])):
            problems.append(f"{order.state.order_id} events go back in time")
        if "pick_started" in names and order.times["pick_started"] < ops.picker_start_hour * 60 - 1e-6:
            problems.append(f"{order.state.order_id} was picked before picker hours")
        if "pick_started" in names and order.times["pick_started"] > ops.picker_end_hour * 60 + 1e-6:
            problems.append(f"{order.state.order_id} started picking after picker hours")
    for record in output.drivers:
        events = by_driver.get(record.driver.driver_id, [])
        state = "off_shift"
        active = 0
        for event in events:
            new_state = event["driver_state"]
            if (state, new_state) not in DRIVER_TRANSITIONS:
                problems.append(f"{record.driver.driver_id} moved from {state} to {new_state} at {event['minute']}")
            if event["event"] == "driver_assigned":
                count = len(event["detail"].split(";"))
                if count > max_batch_orders:
                    problems.append(f"{record.driver.driver_id} took {count} orders at once")
                if event["minute"] >= record.shift_end - 1e-6 or event["minute"] < record.shift_start - 1e-6:
                    problems.append(f"{record.driver.driver_id} was assigned outside the shift")
                active += 1
                if active > 1:
                    problems.append(f"{record.driver.driver_id} holds two trips")
            if new_state == "available" and state in {"delivering", "returning"}:
                active -= 1
            state = new_state
        if state != "off_shift":
            problems.append(f"{record.driver.driver_id} did not complete the shift")
    problems.extend(_resource_problems(output, by_order))
    return problems


def _resource_problems(output: SimOutput, by_order: dict) -> list[str]:
    ops = output.settings.store_operations
    problems = []
    intervals: dict[str, list[tuple[float, int]]] = {}
    staging: dict[str, list[tuple[float, int]]] = {}
    for order in output.orders:
        events = {event["event"]: event["minute"] for event in by_order.get(order.state.order_id, [])}
        store_id = order.state.store_id
        if "pick_started" in events and "staged" in events:
            intervals.setdefault(store_id, []).extend([(events["pick_started"], 1), (events["staged"], -1)])
        if "staged" in events:
            release = events.get("collected", events.get("unserved"))
            if release is None:
                problems.append(f"{order.state.order_id} never left staging")
                continue
            staging.setdefault(store_id, []).extend([(events["staged"], 1), (release, -1)])
    for label, table, limit in (("pickers", intervals, ops.pickers_per_store), ("staging slots", staging, ops.staging_slots_per_store)):
        for store_id, changes in table.items():
            level = 0
            for _minute, change in sorted(changes, key=lambda item: (item[0], item[1])):
                level += change
                if level > limit:
                    problems.append(f"{store_id} used more than {limit} {label}")
                    break
    return problems
