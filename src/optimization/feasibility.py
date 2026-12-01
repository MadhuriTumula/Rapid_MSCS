"""Independent feasibility check of one dispatch replay.

The check recomputes every time from the travel-time table and the order
fields. It does not trust the engine's own bookkeeping. Any message returned
is a violated constraint.
"""

import math

from optimization.dispatch_engine import RunOutput
from optimization.node_times import NodeTimes
from simulation.driver_state_model import STRATEGY_RULES

TOLERANCE = 1e-6


def check_run(output: RunOutput, times: NodeTimes, drivers: dict, max_batch_orders: int, store_nodes: dict) -> list[str]:
    """Return violated constraints. An empty list means the replay is feasible."""
    problems: list[str] = []
    orders = {order.order_id: order for order in output.orders}
    seen: set[str] = set()
    by_driver: dict[str, list[dict]] = {}
    for trip in output.trips:
        by_driver.setdefault(trip["driver_id"], []).append(trip)
        driver = drivers.get(trip["driver_id"])
        if driver is None:
            problems.append(f"{trip['trip_id']} uses an unknown driver")
            continue
        if driver.strategy_id != output.spec.strategy_id:
            problems.append(f"{trip['trip_id']} uses a driver from another strategy")
        if trip["start_minute"] < driver.shift_start_hour * 60 - TOLERANCE:
            problems.append(f"{trip['trip_id']} starts before the shift")
        if trip["finish_minute"] > driver.shift_end_hour * 60 + TOLERANCE:
            problems.append(f"{trip['trip_id']} ends after the shift")
        if trip["trip_type"] == "reposition":
            problems.extend(_check_reposition(trip, driver, times, output))
        else:
            problems.extend(_check_delivery(trip, driver, times, orders, seen, max_batch_orders, store_nodes))
    for driver_id, trips in by_driver.items():
        trips.sort(key=lambda item: (item["start_minute"], item["trip_id"]))
        for previous, current in zip(trips, trips[1:]):
            if current["start_minute"] < previous["finish_minute"] - TOLERANCE:
                problems.append(f"{driver_id} starts {current['trip_id']} before {previous['trip_id']} ends")
            if current["start_node"] != previous["end_node"]:
                problems.append(f"{driver_id} starts {current['trip_id']} away from where {previous['trip_id']} ended")
    for order in output.orders:
        if order.status == "delivered" and order.order_id not in seen:
            problems.append(f"{order.order_id} is delivered without a trip")
        if order.status not in {"delivered", "unserved"}:
            problems.append(f"{order.order_id} ended in status {order.status}")
        if order.status == "unserved" and not order.unserved_reason:
            problems.append(f"{order.order_id} is unserved without a reason")
    return problems


def _check_delivery(trip, driver, times, orders, seen, max_batch_orders, store_nodes) -> list[str]:
    problems = []
    ids = [item for item in trip["order_ids"].split(";") if item]
    if not 1 <= len(ids) <= max_batch_orders or len(ids) != trip["batch_size"]:
        problems.append(f"{trip['trip_id']} has {len(ids)} orders against a limit of {max_batch_orders}")
    if trip["store_id"] not in driver.eligible_store_ids:
        problems.append(f"{trip['trip_id']} uses a store the driver may not serve")
    store_node = store_nodes[trip["store_id"]]
    expected_arrival = trip["start_minute"] + times.time(trip["start_node"], store_node)
    if not math.isfinite(expected_arrival) or abs(expected_arrival - trip["arrive_store_minute"]) > TOLERANCE:
        problems.append(f"{trip['trip_id']} travel to the store does not match the network time")
    if trip["pickup_minute"] < trip["arrive_store_minute"] - TOLERANCE:
        problems.append(f"{trip['trip_id']} picks up before reaching the store")
    clock = trip["pickup_minute"]
    position = store_node
    for order_id in ids:
        order = orders.get(order_id)
        if order is None:
            problems.append(f"{trip['trip_id']} lists unknown order {order_id}")
            continue
        if order_id in seen:
            problems.append(f"{order_id} appears on two trips")
        seen.add(order_id)
        if order.store_id != trip["store_id"]:
            problems.append(f"{order_id} is batched with orders from another store")
        if driver.strategy_id == "zone_based" and order.zone_id != driver.zone_id:
            problems.append(f"{order_id} is outside the zone driver's zone")
        if order.trip_id != trip["trip_id"] or order.driver_id != trip["driver_id"]:
            problems.append(f"{order_id} does not point back to its trip")
        if trip["start_minute"] < order.created - TOLERANCE:
            problems.append(f"{order_id} is dispatched before it was placed")
        if trip["pickup_minute"] < order.ready - TOLERANCE:
            problems.append(f"{order_id} is collected before it is ready")
        clock += times.time(position, order.household_node)
        position = order.household_node
        if order.delivered_time is None or abs(clock - order.delivered_time) > TOLERANCE:
            problems.append(f"{order_id} delivery time does not match the route")
        if clock > order.latest + TOLERANCE:
            problems.append(f"{order_id} is delivered after its latest time")
    if abs(clock - trip["last_drop_minute"]) > TOLERANCE:
        problems.append(f"{trip['trip_id']} last drop does not match the route")
    returns_home = STRATEGY_RULES[driver.strategy_id]["returns_to_home_after_delivery"]
    finish = clock
    if returns_home:
        finish += times.time(position, trip["end_node"])
    elif trip["end_node"] != position:
        problems.append(f"{trip['trip_id']} ends away from the last customer")
    elif not any(
        math.isfinite(times.time(position, store_nodes[store_id]))
        for store_id in driver.eligible_store_ids
        if store_id in store_nodes
    ):
        problems.append(f"{trip['trip_id']} leaves the driver where no eligible store can be reached")
    if abs(finish - trip["finish_minute"]) > TOLERANCE:
        problems.append(f"{trip['trip_id']} finish time does not match the route")
    return problems


def _check_reposition(trip, driver, times, output) -> list[str]:
    problems = []
    if not STRATEGY_RULES[driver.strategy_id]["repositions_when_idle"] or not output.spec.repositioning:
        problems.append(f"{trip['trip_id']} repositions a driver whose run does not allow it")
    if trip["reposition_target_id"] not in driver.reposition_location_ids:
        problems.append(f"{trip['trip_id']} moves to a location that is not a candidate")
    travel = times.time(trip["start_node"], trip["end_node"])
    if not math.isfinite(travel) or abs(trip["start_minute"] + travel - trip["finish_minute"]) > TOLERANCE:
        problems.append(f"{trip['trip_id']} reposition time does not match the network time")
    return problems
