"""Build one synthetic fleet for each delivery strategy.

The three fleets have the same driver count. They are alternative operating
plans, not three crews working at the same time. Every driver starts off shift
at a real coordinate taken from a store or a zone anchor.
"""

from simulation.driver_state_model import STRATEGY_RULES, Driver
from utils.exceptions import ProjectError


def even_split(total: int, keys: list[str]) -> dict[str, int]:
    """Divide drivers across sorted keys. Earlier keys receive the remainder."""
    if total <= 0:
        raise ProjectError("driver_count must be positive")
    if not keys:
        raise ProjectError("there is nowhere to place drivers")
    ordered = list(keys)
    base, extra = divmod(total, len(ordered))
    return {key: base + (1 if index < extra else 0) for index, key in enumerate(ordered)}


def build_roster(
    stores: list[dict],
    zones: list[dict],
    *,
    driver_count: int,
    shift_start_hour: int,
    shift_end_hour: int,
    max_batch_orders: int = 1,
) -> list[Driver]:
    """Create the three fleets from store and zone anchors."""
    if not stores:
        raise ProjectError("the roster requires at least one snapped store")
    if not zones:
        raise ProjectError("the roster requires at least one zone")
    store_rows = sorted(stores, key=lambda item: item["store_id"])
    zone_rows = sorted(zones, key=lambda item: item["zone_id"])
    all_store_ids = tuple(item["store_id"] for item in store_rows)
    reposition_ids = all_store_ids + tuple(item["zone_id"] for item in zone_rows)
    drivers: list[Driver] = []
    drivers.extend(
        _anchored_fleet(store_rows, driver_count, shift_start_hour, shift_end_hour, max_batch_orders)
    )
    drivers.extend(
        _zone_fleet(zone_rows, driver_count, shift_start_hour, shift_end_hour, max_batch_orders)
    )
    drivers.extend(
        _dynamic_fleet(
            store_rows,
            reposition_ids,
            driver_count,
            shift_start_hour,
            shift_end_hour,
            max_batch_orders,
        )
    )
    if len(drivers) != driver_count * len(STRATEGY_RULES):
        raise ProjectError("each strategy must receive the same driver count")
    return drivers


def _anchored_fleet(stores, driver_count, start, end, max_batch) -> list[Driver]:
    counts = even_split(driver_count, [item["store_id"] for item in stores])
    drivers = []
    number = 1
    for store in stores:
        for _repeat in range(counts[store["store_id"]]):
            drivers.append(
                _driver(
                    number=number,
                    strategy_id="store_anchored",
                    latitude=store["latitude"],
                    longitude=store["longitude"],
                    home_id=store["store_id"],
                    zone_id=store["zone_id"],
                    eligible=(store["store_id"],),
                    reposition=(),
                    start=start,
                    end=end,
                    max_batch=max_batch,
                )
            )
            number += 1
    return drivers


def _zone_fleet(zones, driver_count, start, end, max_batch) -> list[Driver]:
    counts = even_split(driver_count, [item["zone_id"] for item in zones])
    drivers = []
    number = 1
    for zone in zones:
        eligible = tuple(zone["eligible_store_ids"])
        for _repeat in range(counts[zone["zone_id"]]):
            drivers.append(
                _driver(
                    number=number,
                    strategy_id="zone_based",
                    latitude=zone["latitude"],
                    longitude=zone["longitude"],
                    home_id=zone["anchor_id"],
                    zone_id=zone["zone_id"],
                    eligible=eligible,
                    reposition=(),
                    start=start,
                    end=end,
                    max_batch=max_batch,
                )
            )
            number += 1
    return drivers


def _dynamic_fleet(stores, reposition_ids, driver_count, start, end, max_batch) -> list[Driver]:
    counts = even_split(driver_count, [item["store_id"] for item in stores])
    drivers = []
    number = 1
    for store in stores:
        for _repeat in range(counts[store["store_id"]]):
            drivers.append(
                _driver(
                    number=number,
                    strategy_id="dynamic_repositioning",
                    latitude=store["latitude"],
                    longitude=store["longitude"],
                    home_id=store["store_id"],
                    zone_id=store["zone_id"],
                    eligible=tuple(item["store_id"] for item in stores),
                    reposition=tuple(reposition_ids),
                    start=start,
                    end=end,
                    max_batch=max_batch,
                )
            )
            number += 1
    return drivers


def _driver(
    *,
    number: int,
    strategy_id: str,
    latitude: float,
    longitude: float,
    home_id: str,
    zone_id: str,
    eligible: tuple[str, ...],
    reposition: tuple[str, ...],
    start: int,
    end: int,
    max_batch: int,
) -> Driver:
    return Driver(
        driver_id=f"drv-{strategy_id}-{number:02d}",
        strategy_id=strategy_id,
        state="off_shift",
        latitude=round(float(latitude), 7),
        longitude=round(float(longitude), 7),
        shift_start_hour=start,
        shift_end_hour=end,
        capacity_orders=1,
        active_order_ids=(),
        home_id=home_id,
        home_latitude=round(float(latitude), 7),
        home_longitude=round(float(longitude), 7),
        zone_id=zone_id,
        eligible_store_ids=eligible,
        reposition_location_ids=reposition,
        reposition_target_id=None,
        max_batch_orders=max_batch,
    )
