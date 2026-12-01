"""Driver states for the three delivery strategies.

A driver is a synthetic worker, not an observed person. This module enforces
where a driver may be and which transition is legal. It does not choose the
best driver for an order. That dispatch decision is a later phase.

Strategy A, store-anchored, returns the driver to one home store and cannot
reposition. Strategy B, zone-based, may serve the stores eligible for its zone
and stays at the customer after delivery. Strategy C, dynamic repositioning,
may move while idle to a listed candidate and is not available during that move.
"""

from dataclasses import dataclass, replace

from utils.config import AVAILABILITY_RULES, DRIVER_STATES, STRATEGY_FLAGS
from utils.exceptions import ProjectError

RETURNS_HOME = {
    "store_anchored": True,
    "zone_based": False,
    "dynamic_repositioning": False,
}
STRATEGY_RULES = {
    strategy_id: {
        "driver_may_switch_stores": flags["driver_may_switch_stores"],
        "repositions_when_idle": flags["repositions_when_idle"],
        "returns_to_home_after_delivery": RETURNS_HOME[strategy_id],
    }
    for strategy_id, flags in STRATEGY_FLAGS.items()
}
BUSY_STATES = {
    "assigned",
    "waiting_for_order_readiness",
    "delivering",
    "returning",
}


@dataclass(frozen=True)
class Driver:
    driver_id: str
    strategy_id: str
    state: str
    latitude: float
    longitude: float
    shift_start_hour: int
    shift_end_hour: int
    capacity_orders: int
    active_order_ids: tuple[str, ...]
    home_id: str
    home_latitude: float
    home_longitude: float
    zone_id: str
    eligible_store_ids: tuple[str, ...]
    reposition_location_ids: tuple[str, ...]
    reposition_target_id: str | None = None
    max_batch_orders: int = 1

    def __post_init__(self) -> None:
        object.__setattr__(self, "active_order_ids", tuple(self.active_order_ids))
        object.__setattr__(self, "eligible_store_ids", tuple(self.eligible_store_ids))
        object.__setattr__(self, "reposition_location_ids", tuple(self.reposition_location_ids))
        object.__setattr__(self, "latitude", float(self.latitude))
        object.__setattr__(self, "longitude", float(self.longitude))
        object.__setattr__(self, "home_latitude", float(self.home_latitude))
        object.__setattr__(self, "home_longitude", float(self.home_longitude))
        _validate(self)

    def start_shift(self, hour: int) -> "Driver":
        _require_hour(hour)
        if self.state != "off_shift":
            raise ProjectError("the driver is already on shift")
        if not self.shift_start_hour <= hour < self.shift_end_hour:
            raise ProjectError("the shift has not started")
        _require_location(self.latitude, self.longitude, "driver")
        return replace(self, state="available")

    def end_shift(self) -> "Driver":
        if self.state != "available" or self.active_order_ids:
            raise ProjectError("a driver can leave the shift only while available")
        return replace(self, state="off_shift")

    def assign_order(self, order_id: str, store_id: str, hour: int) -> "Driver":
        """Accept one order. A second order, an off-shift driver, or a delivery in progress is rejected."""
        return self.assign_batch((order_id,), store_id, hour)

    def assign_batch(self, order_ids: tuple[str, ...], store_id: str, hour: int) -> "Driver":
        """Accept one trip: one order, or a batch collected together at one store.

        The trip is a single dispatch. Nothing more can be added until it ends.
        """
        _require_hour(hour)
        _require_location(self.latitude, self.longitude, "driver")
        if self.state == "off_shift" or not self.shift_start_hour <= hour < self.shift_end_hour:
            raise ProjectError("A driver cannot be assigned while off shift")
        if self.state == "delivering":
            raise ProjectError("A driver must not be treated as available while delivering")
        if self.state in BUSY_STATES or self.active_order_ids:
            raise ProjectError("A driver cannot receive two simultaneous deliveries")
        if self.state != "available":
            raise ProjectError(f"A driver cannot be assigned while {self.state.replace('_', ' ')}")
        orders = tuple(order_ids)
        if not orders or any(not isinstance(item, str) or item.strip() == "" for item in orders):
            raise ProjectError("the order id is missing")
        if len(set(orders)) != len(orders):
            raise ProjectError("a batch cannot list the same order twice")
        if len(orders) > self.max_batch_orders:
            raise ProjectError(f"a batch is limited to {self.max_batch_orders} orders")
        if store_id not in self.eligible_store_ids:
            raise ProjectError("The order store is not eligible for this driver")
        return replace(self, state="assigned", active_order_ids=orders)

    def mark_waiting(self) -> "Driver":
        if self.state != "assigned":
            raise ProjectError("the driver is not assigned")
        return replace(self, state="waiting_for_order_readiness")

    def begin_delivery(self) -> "Driver":
        if self.state != "waiting_for_order_readiness":
            raise ProjectError("the driver is not waiting for order readiness")
        return replace(self, state="delivering")

    def complete_delivery(self, customer_latitude: float, customer_longitude: float) -> "Driver":
        """Finish the drop-off. Store-anchored drivers then start the return trip."""
        if self.state != "delivering":
            raise ProjectError("the driver is not delivering")
        _require_location(customer_latitude, customer_longitude, "customer")
        if STRATEGY_RULES[self.strategy_id]["returns_to_home_after_delivery"]:
            return replace(
                self,
                state="returning",
                latitude=float(customer_latitude),
                longitude=float(customer_longitude),
            )
        return replace(
            self,
            state="available",
            latitude=float(customer_latitude),
            longitude=float(customer_longitude),
            active_order_ids=(),
        )

    def complete_return(self) -> "Driver":
        if not STRATEGY_RULES[self.strategy_id]["returns_to_home_after_delivery"]:
            raise ProjectError("this strategy does not return the driver to a home store")
        if self.state != "returning":
            raise ProjectError("the driver is not returning")
        return replace(
            self,
            state="available",
            latitude=self.home_latitude,
            longitude=self.home_longitude,
            active_order_ids=(),
        )

    def begin_reposition(self, target_id: str) -> "Driver":
        rules = STRATEGY_RULES[self.strategy_id]
        if not rules["repositions_when_idle"]:
            raise ProjectError("this strategy does not reposition idle drivers")
        if self.state != "available" or self.active_order_ids:
            raise ProjectError("a driver can reposition only while available")
        if target_id not in self.reposition_location_ids:
            raise ProjectError("the reposition location is not a candidate for this driver")
        return replace(self, state="repositioning", reposition_target_id=target_id)

    def complete_reposition(self, latitude: float, longitude: float) -> "Driver":
        if self.state != "repositioning" or not self.reposition_target_id:
            raise ProjectError("the driver is not repositioning")
        _require_location(latitude, longitude, "reposition")
        return replace(
            self,
            state="available",
            latitude=float(latitude),
            longitude=float(longitude),
            reposition_target_id=None,
        )

    def as_dict(self) -> dict[str, object]:
        rules = STRATEGY_RULES[self.strategy_id]
        return {
            "driver_id": self.driver_id,
            "strategy_id": self.strategy_id,
            "state": self.state,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "shift_start_hour": self.shift_start_hour,
            "shift_end_hour": self.shift_end_hour,
            "capacity_orders": self.capacity_orders,
            "max_batch_orders": self.max_batch_orders,
            "active_order_ids": list(self.active_order_ids),
            "home_id": self.home_id,
            "home_latitude": self.home_latitude,
            "home_longitude": self.home_longitude,
            "zone_id": self.zone_id,
            "eligible_store_ids": list(self.eligible_store_ids),
            "reposition_location_ids": list(self.reposition_location_ids),
            "reposition_target_id": self.reposition_target_id,
            "driver_may_switch_stores": rules["driver_may_switch_stores"],
            "repositions_when_idle": rules["repositions_when_idle"],
            "returns_to_home_after_delivery": rules["returns_to_home_after_delivery"],
            "data_class": "synthetic",
        }

    @classmethod
    def from_dict(cls, payload: dict) -> "Driver":
        driver = cls(
            driver_id=payload["driver_id"],
            strategy_id=payload["strategy_id"],
            state=payload["state"],
            latitude=payload["latitude"],
            longitude=payload["longitude"],
            shift_start_hour=payload["shift_start_hour"],
            shift_end_hour=payload["shift_end_hour"],
            capacity_orders=payload["capacity_orders"],
            active_order_ids=tuple(payload.get("active_order_ids") or ()),
            home_id=payload["home_id"],
            home_latitude=payload["home_latitude"],
            home_longitude=payload["home_longitude"],
            zone_id=payload["zone_id"],
            eligible_store_ids=tuple(payload.get("eligible_store_ids") or ()),
            reposition_location_ids=tuple(payload.get("reposition_location_ids") or ()),
            reposition_target_id=payload.get("reposition_target_id"),
            max_batch_orders=payload["max_batch_orders"],
        )
        rules = STRATEGY_RULES[driver.strategy_id]
        for key, expected in rules.items():
            if key in payload and payload[key] != expected:
                raise ProjectError(f"{driver.driver_id} {key} does not match the {driver.strategy_id} strategy")
        return driver


def exercise_driver(driver: Driver, customer: tuple[float, float]) -> list[dict[str, str]]:
    """Walk one legal shift and the rejected transitions. A failed check raises."""
    rows: list[dict[str, str]] = []

    def record(check: str) -> None:
        rows.append(
            {
                "driver_id": driver.driver_id,
                "strategy_id": driver.strategy_id,
                "check": check,
                "result": "pass",
                "detail": "",
            }
        )

    hour = driver.shift_start_hour
    if driver.eligible_store_ids:
        store_id = driver.eligible_store_ids[0]
        _expect_failure(lambda: driver.assign_order("order-1", store_id, hour), "off shift")
        record("reject_off_shift_assignment")
        current = driver.start_shift(hour)
        record("start_shift")
        oversized = tuple(f"batch-{index}" for index in range(driver.max_batch_orders + 1))
        _expect_failure(lambda: current.assign_batch(oversized, store_id, hour), "limited")
        record("reject_oversized_batch")
        if driver.max_batch_orders > 1:
            batch = current.assign_batch(oversized[:-1], store_id, hour)
            _expect_failure(lambda: batch.assign_order("order-2", store_id, hour), "two simultaneous")
            record("accept_one_batch_trip")
        current = current.assign_order("order-1", store_id, hour)
        record("assign_one_order")
        _expect_failure(lambda: current.assign_order("order-2", store_id, hour), "two simultaneous")
        record("reject_second_delivery")
        current = current.mark_waiting().begin_delivery()
        _expect_failure(lambda: current.assign_order("order-2", store_id, hour), "delivering")
        record("reject_assignment_while_delivering")
        current = current.complete_delivery(customer[0], customer[1])
        if STRATEGY_RULES[driver.strategy_id]["returns_to_home_after_delivery"]:
            if current.state != "returning":
                raise ProjectError("store-anchored delivery did not enter the return state")
            current = current.complete_return()
            if (current.latitude, current.longitude) != (current.home_latitude, current.home_longitude):
                raise ProjectError("store-anchored driver did not return to the home store")
            record("return_to_home_store")
        else:
            if current.state != "available" or current.active_order_ids:
                raise ProjectError("pooled delivery did not release the driver at the customer")
            record("available_at_customer")
    else:
        _expect_failure(lambda: driver.start_shift(hour).assign_order("order-1", "missing-store", hour), "not eligible")
        record("reject_missing_store")
        current = driver.start_shift(hour)
    if STRATEGY_RULES[driver.strategy_id]["repositions_when_idle"]:
        alternatives = [item for item in driver.reposition_location_ids if item != driver.home_id]
        target = alternatives[0] if alternatives else driver.reposition_location_ids[0]
        current = current.begin_reposition(target)
        if current.state != "repositioning":
            raise ProjectError("repositioning did not change the driver state")
        reject_store = driver.eligible_store_ids[0] if driver.eligible_store_ids else "missing-store"
        _expect_failure(
            lambda: current.assign_order("order-3", reject_store, hour),
            "repositioning",
        )
        record("unavailable_while_repositioning")
        current = current.complete_reposition(customer[0], customer[1])
        record("complete_reposition")
    else:
        _expect_failure(lambda: current.begin_reposition("not-a-candidate"), "does not reposition")
        record("reject_reposition")
    current = current.end_shift()
    if current.state != "off_shift":
        raise ProjectError("end_shift did not take the driver off shift")
    reject_store = driver.eligible_store_ids[0] if driver.eligible_store_ids else "missing-store"
    _expect_failure(
        lambda: current.assign_order("order-4", reject_store, hour),
        "off shift",
    )
    record("end_shift")
    return rows


def strategy_document() -> dict[str, object]:
    """Rules written beside the roster. The text matches the state model."""
    notes = {
        "store_anchored": (
            "The driver starts at one store, accepts orders only from that store, "
            "and returns there after delivery. Idle repositioning is not allowed."
        ),
        "zone_based": (
            "The driver starts at the zone anchor and may accept an order from any "
            "store eligible for that zone. After delivery the driver is available at "
            "the customer and is not sent back to a home store."
        ),
        "dynamic_repositioning": (
            "The driver may accept an order from any selected store and, while idle, "
            "may move to another store or zone anchor. The driver is not available "
            "during the repositioning trip. Whether the move is worth its travel "
            "cost is a later decision."
        ),
    }
    return {
        "data_class": "assumed_input",
        "driver_states": list(DRIVER_STATES),
        "availability_rules": list(AVAILABILITY_RULES),
        "strategies": [
            {"id": strategy_id, **rules, "note": notes[strategy_id]}
            for strategy_id, rules in STRATEGY_RULES.items()
        ],
        "dispatch_status": "not_run",
        "note": (
            "Phase 5 records driver states, zones, and strategy constraints. "
            "It does not dispatch orders and it does not compare strategy performance."
        ),
    }


def _validate(driver: Driver) -> None:
    if driver.strategy_id not in STRATEGY_RULES:
        raise ProjectError(f"unknown strategy {driver.strategy_id}")
    if driver.state not in DRIVER_STATES:
        raise ProjectError(f"unknown driver state {driver.state}")
    if driver.capacity_orders != 1:
        raise ProjectError("A driver cannot receive two simultaneous deliveries")
    if isinstance(driver.max_batch_orders, bool) or driver.max_batch_orders not in {1, 2, 3}:
        raise ProjectError("max_batch_orders must be 1, 2, or 3")
    if not isinstance(driver.driver_id, str) or driver.driver_id.strip() == "":
        raise ProjectError("the driver id is missing")
    if not isinstance(driver.home_id, str) or driver.home_id.strip() == "":
        raise ProjectError("the driver home is missing")
    if not isinstance(driver.zone_id, str) or driver.zone_id.strip() == "":
        raise ProjectError("the driver zone is missing")
    _require_location(driver.latitude, driver.longitude, "driver")
    _require_location(driver.home_latitude, driver.home_longitude, "driver home")
    if driver.shift_start_hour >= driver.shift_end_hour:
        raise ProjectError("the driver shift is empty")
    rules = STRATEGY_RULES[driver.strategy_id]
    if rules["repositions_when_idle"] and not driver.reposition_location_ids:
        raise ProjectError("a repositioning strategy requires candidate locations")
    if not rules["repositions_when_idle"] and driver.reposition_location_ids:
        raise ProjectError("this strategy does not reposition, so it cannot list reposition locations")
    if driver.strategy_id == "store_anchored":
        if driver.eligible_store_ids != (driver.home_id,):
            raise ProjectError("a store-anchored driver must be eligible only for the home store")
    if driver.state in {"available", "off_shift"} and driver.active_order_ids:
        raise ProjectError("this state cannot hold an order")
    if driver.state == "repositioning" and driver.active_order_ids:
        raise ProjectError("a repositioning driver cannot hold an order")
    if driver.state in BUSY_STATES and not 1 <= len(driver.active_order_ids) <= driver.max_batch_orders:
        raise ProjectError("this state requires one trip of one to max_batch_orders orders")
    if driver.state == "repositioning":
        if driver.reposition_target_id not in driver.reposition_location_ids:
            raise ProjectError("the reposition target is not a candidate")
    elif driver.reposition_target_id not in {None, ""}:
        raise ProjectError("only a repositioning driver can have a reposition target")


def _require_location(latitude: float, longitude: float, where: str) -> None:
    try:
        lat = float(latitude)
        lon = float(longitude)
    except (TypeError, ValueError) as exc:
        raise ProjectError(f"A driver must have a valid location ({where})") from exc
    if not -90 <= lat <= 90 or not -180 <= lon <= 180:
        raise ProjectError(f"A driver must have a valid location ({where})")


def _require_hour(hour: int) -> None:
    if isinstance(hour, bool) or not isinstance(hour, int) or not 0 <= hour <= 24:
        raise ProjectError("hour must be an integer from 0 through 24")


def _expect_failure(action, phrase: str) -> None:
    try:
        action()
    except ProjectError as exc:
        if phrase not in str(exc):
            raise ProjectError(f"expected a rejection containing '{phrase}', got: {exc}") from exc
        return
    raise ProjectError(f"expected a rejection containing '{phrase}'")
