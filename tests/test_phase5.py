"""Phase 5 zones, driver states, and strategy rules."""

import numpy as np
import pytest

from demand.randomness import seeded_generator
from gis.zones import kmeans, majority_label, repair_empty_zones
from simulation.driver_state_model import Driver, exercise_driver
from simulation.roster import even_split
from utils.exceptions import ProjectError


def _driver(**overrides) -> Driver:
    payload = {
        "driver_id": "drv-1",
        "strategy_id": "store_anchored",
        "state": "off_shift",
        "latitude": 33.85,
        "longitude": -84.37,
        "shift_start_hour": 8,
        "shift_end_hour": 21,
        "capacity_orders": 1,
        "active_order_ids": (),
        "home_id": "store-a",
        "home_latitude": 33.85,
        "home_longitude": -84.37,
        "zone_id": "zone-01",
        "eligible_store_ids": ("store-a",),
        "reposition_location_ids": (),
    }
    payload.update(overrides)
    return Driver(**payload)


def test_even_split_gives_earlier_keys_the_remainder() -> None:
    assert even_split(8, ["a", "b", "c", "d"]) == {"a": 2, "b": 2, "c": 2, "d": 2}
    assert even_split(5, ["a", "b"]) == {"a": 3, "b": 2}


def test_kmeans_separates_distant_groups_and_repeats() -> None:
    points = np.array([[0.0, 0.0], [0.2, 0.1], [50.0, 50.0], [50.2, 50.1]])
    labels, _centers = kmeans(points, 2, seeded_generator(1, 2), 25)
    assert labels[0] == labels[1]
    assert labels[2] == labels[3]
    assert labels[0] != labels[2]
    again, _centers = kmeans(points, 2, seeded_generator(1, 2), 25)
    assert np.array_equal(labels, again)


def test_majority_and_empty_zone_repair() -> None:
    assert majority_label([1, 0, 0]) == 0
    assert majority_label([1, 0]) == 0
    labels = np.array([0, 0, 0])
    centroids = np.array([[0.0, 0.0], [1.0, 0.0], [20.0, 0.0]])
    centers = np.array([[0.0, 0.0], [20.0, 0.0]])
    repaired = repair_empty_zones(labels, centroids, centers)
    assert set(repaired.tolist()) == {0, 1}
    assert repaired[2] == 1


def test_store_anchored_driver_rejects_a_second_store_and_a_second_order() -> None:
    driver = _driver()
    with pytest.raises(ProjectError, match="off shift"):
        driver.assign_order("order-1", "store-a", 9)
    available = driver.start_shift(9)
    with pytest.raises(ProjectError, match="not eligible"):
        available.assign_order("order-2", "store-b", 9)
    working = available.assign_order("order-1", "store-a", 9)
    with pytest.raises(ProjectError, match="two simultaneous"):
        working.assign_order("order-2", "store-a", 9)
    delivering = working.mark_waiting().begin_delivery()
    with pytest.raises(ProjectError, match="delivering"):
        delivering.assign_order("order-2", "store-a", 9)
    returned = delivering.complete_delivery(33.86, -84.36).complete_return()
    assert returned.state == "available"
    assert (returned.latitude, returned.longitude) == (returned.home_latitude, returned.home_longitude)
    with pytest.raises(ProjectError, match="does not reposition"):
        returned.begin_reposition("store-b")


def test_zone_driver_can_serve_another_eligible_store() -> None:
    driver = _driver(
        strategy_id="zone_based",
        eligible_store_ids=("store-a", "store-b"),
    )
    working = driver.start_shift(9).assign_order("order-1", "store-b", 9)
    finished = working.mark_waiting().begin_delivery().complete_delivery(33.86, -84.36)
    assert finished.state == "available"
    assert finished.active_order_ids == ()
    assert finished.latitude == pytest.approx(33.86)


def test_dynamic_driver_is_unavailable_while_repositioning() -> None:
    driver = _driver(
        strategy_id="dynamic_repositioning",
        eligible_store_ids=("store-a", "store-b"),
        reposition_location_ids=("store-a", "zone-01"),
    )
    idle = driver.start_shift(9)
    moving = idle.begin_reposition("zone-01")
    assert moving.state == "repositioning"
    with pytest.raises(ProjectError, match="repositioning"):
        moving.assign_order("order-1", "store-a", 9)
    parked = moving.complete_reposition(33.86, -84.36)
    assert parked.state == "available"
    assert parked.reposition_target_id is None


def test_invalid_location_and_extra_capacity_are_rejected() -> None:
    with pytest.raises(ProjectError, match="valid location"):
        _driver(latitude=120)
    with pytest.raises(ProjectError, match="two simultaneous"):
        _driver(capacity_orders=2)


def test_batch_is_one_trip_within_the_batch_limit() -> None:
    driver = _driver(max_batch_orders=3).start_shift(9)
    with pytest.raises(ProjectError, match="limited to 3"):
        driver.assign_batch(("o1", "o2", "o3", "o4"), "store-a", 9)
    with pytest.raises(ProjectError, match="twice"):
        driver.assign_batch(("o1", "o1"), "store-a", 9)
    working = driver.assign_batch(("o1", "o2", "o3"), "store-a", 9)
    assert working.active_order_ids == ("o1", "o2", "o3")
    with pytest.raises(ProjectError, match="two simultaneous"):
        working.assign_order("o4", "store-a", 9)
    assert Driver.from_dict(working.as_dict()) == working
    with pytest.raises(ProjectError, match="limited to 1"):
        _driver().start_shift(9).assign_batch(("o1", "o2"), "store-a", 9)


def test_exercise_passes_for_each_strategy() -> None:
    anchored = _driver(driver_id="drv-store_anchored-01")
    pooled = _driver(
        driver_id="drv-zone_based-01",
        strategy_id="zone_based",
        eligible_store_ids=("store-a", "store-b"),
    )
    dynamic = _driver(
        driver_id="drv-dynamic_repositioning-01",
        strategy_id="dynamic_repositioning",
        eligible_store_ids=("store-a", "store-b"),
        reposition_location_ids=("store-a", "zone-01"),
    )
    for driver in (anchored, pooled, dynamic):
        rows = exercise_driver(driver, (33.86, -84.36))
        assert rows
        assert all(row["result"] == "pass" for row in rows)
