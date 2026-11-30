"""Capacitated household-to-store assignment.

The decision this phase records is which eligible store, if any, is the
household's fulfillment hub.

Decision variables, for each household h and store s:

- y(h, s) is 1 when household h is assigned to store s.
- u(h) is 1 when household h is unserved.

Objective:

- Minimize the sum of travel time t(h, s) * y(h, s).

Constraints:

- Each household is assigned to one store or is unserved.
- y(h, s) is 0 when the household cannot snap to the network, the store
  cannot reach the household's node, or t(h, s) is above the threshold.
- The number of households assigned to store s is at most the configured
  capacity. Capacity is floor(share * household count) for every store.

The procedure is a greedy heuristic. Households are considered in ascending
order of their best travel time and take the nearest store that still has
capacity. This is not an exact transportation solver, and a feasible result
is not claimed to be optimal. Dispatch optimization remains a later phase.
"""

import math
from dataclasses import dataclass

from utils.exceptions import ProjectError


@dataclass(frozen=True)
class HouseholdAccess:
    household_id: str
    snapped: bool
    snap_distance_m: float | None
    household_node_id: str
    times_minutes: dict[str, float | None]


@dataclass(frozen=True)
class HouseholdAssignment:
    household_id: str
    assignment_status: str
    assigned_store_id: str
    travel_time_minutes: float | None
    nearest_store_id: str
    nearest_travel_time_minutes: float | None
    eligible_store_count: int
    capacity_blocked_store_id: str
    unserved_reason: str
    snap_distance_m: float | None
    household_snapped: bool

    def as_dict(self) -> dict[str, object]:
        return {
            "household_id": self.household_id,
            "assignment_status": self.assignment_status,
            "assigned_store_id": self.assigned_store_id,
            "travel_time_minutes": _blank_number(self.travel_time_minutes),
            "nearest_store_id": self.nearest_store_id,
            "nearest_travel_time_minutes": _blank_number(self.nearest_travel_time_minutes),
            "eligible_store_count": self.eligible_store_count,
            "capacity_blocked_store_id": self.capacity_blocked_store_id,
            "unserved_reason": self.unserved_reason,
            "snap_distance_m": _blank_number(self.snap_distance_m),
            "household_snapped": self.household_snapped,
            "data_class": "derived",
        }


def store_capacity(household_count: int, max_share: float) -> int:
    """Capacity of one store under the configured share. It is not a measured limit."""
    if household_count < 0 or not 0 < max_share <= 1:
        raise ProjectError("store capacity requires a non-negative count and a share from 0 to 1")
    return int(math.floor(household_count * max_share))


def assign_households(
    access: list[HouseholdAccess],
    store_ids: list[str],
    threshold_minutes: float,
    capacity_per_store: int,
) -> list[HouseholdAssignment]:
    """Assign each household or record why it is unserved."""
    if threshold_minutes <= 0:
        raise ProjectError("assignment threshold must be positive")
    if capacity_per_store < 0:
        raise ProjectError("store capacity cannot be negative")
    if len(set(store_ids)) != len(store_ids):
        raise ProjectError("store ids must be unique")
    remaining = {store_id: capacity_per_store for store_id in store_ids}
    ordered = sorted(access, key=lambda item: (_best_time(item), item.household_id))
    assignments = [_assign_one(item, store_ids, threshold_minutes, remaining) for item in ordered]
    assignments.sort(key=lambda item: item.household_id)
    return assignments


def _assign_one(item, store_ids, threshold_minutes, remaining) -> HouseholdAssignment:
    times = {store_id: item.times_minutes.get(store_id) for store_id in store_ids}
    finite = sorted((time_minutes, store_id) for store_id, time_minutes in times.items() if time_minutes is not None)
    nearest_store = finite[0][1] if finite else ""
    nearest_time = finite[0][0] if finite else None
    eligible = [(time_minutes, store_id) for time_minutes, store_id in finite if time_minutes <= threshold_minutes]
    base = {
        "household_id": item.household_id,
        "nearest_store_id": nearest_store,
        "nearest_travel_time_minutes": nearest_time,
        "eligible_store_count": len(eligible),
        "snap_distance_m": item.snap_distance_m,
        "household_snapped": item.snapped,
    }
    if not item.snapped:
        return HouseholdAssignment(
            assignment_status="unserved",
            assigned_store_id="",
            travel_time_minutes=None,
            capacity_blocked_store_id="",
            unserved_reason="beyond_snap_distance",
            **base,
        )
    if not finite:
        return HouseholdAssignment(
            assignment_status="unserved",
            assigned_store_id="",
            travel_time_minutes=None,
            capacity_blocked_store_id="",
            unserved_reason="unreachable",
            **base,
        )
    if not eligible:
        return HouseholdAssignment(
            assignment_status="unserved",
            assigned_store_id="",
            travel_time_minutes=None,
            capacity_blocked_store_id="",
            unserved_reason="beyond_travel_threshold",
            **base,
        )
    chosen = None
    blocked = ""
    for time_minutes, store_id in eligible:
        if remaining[store_id] > 0:
            chosen = (store_id, time_minutes)
            break
        if blocked == "":
            blocked = store_id
    if chosen is None:
        return HouseholdAssignment(
            assignment_status="unserved",
            assigned_store_id="",
            travel_time_minutes=None,
            capacity_blocked_store_id=blocked,
            unserved_reason="capacity",
            **base,
        )
    remaining[chosen[0]] -= 1
    blocked = "" if eligible[0][1] == chosen[0] else eligible[0][1]
    return HouseholdAssignment(
        assignment_status="assigned",
        assigned_store_id=chosen[0],
        travel_time_minutes=chosen[1],
        capacity_blocked_store_id=blocked,
        unserved_reason="",
        **base,
    )


def _best_time(item: HouseholdAccess) -> float:
    finite = [time_minutes for time_minutes in item.times_minutes.values() if time_minutes is not None]
    if not item.snapped or not finite:
        return math.inf
    return min(finite)


def _blank_number(value: float | None) -> float | str:
    if value is None:
        return ""
    return value
