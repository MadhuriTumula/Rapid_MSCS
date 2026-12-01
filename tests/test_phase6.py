"""Phase 6 routing, dispatch model, replay engine, and feasibility checks."""

import copy
import itertools
import math
from dataclasses import replace

import networkx as nx
import numpy as np
import pytest

from optimization.dispatch_engine import EngineSettings, RunSpec, run_dispatch
from optimization.dispatch_model import (
    DriverView,
    OrderState,
    RoundSettings,
    build_candidates,
    deferral_penalties,
    solve_greedy,
    solve_milp,
    store_bundles,
)
from optimization.feasibility import check_run
from optimization.node_times import NodeTimes
from optimization.repositioning import choose_repositions, shortage_probability
from optimization.routing import Stop, best_route
from simulation.driver_state_model import Driver
from utils.exceptions import ProjectError

SETTINGS = RoundSettings(
    lookahead_minutes=5,
    batch_window_minutes=10,
    batch_candidate_limit=10,
    max_batch_orders=3,
    lateness_weight=2.0,
    unserved_penalty=240,
    store_workload_weight=1.0,
    balance_weight_per_hour=1.0,
    urgency_window_minutes=15,
)
STORE_NODES = {"store-a": "S1", "store-b": "S2"}


def _graph() -> nx.MultiDiGraph:
    """S1 - H1 - H2 - S2 in a line, a spur S1 - H3 - H4, and a one-way dead end H1 -> X."""
    graph = nx.MultiDiGraph()
    coordinates = {
        "S1": (33.850, -84.370),
        "H1": (33.851, -84.369),
        "H2": (33.852, -84.368),
        "S2": (33.853, -84.367),
        "H3": (33.849, -84.371),
        "H4": (33.848, -84.372),
        "X": (33.851, -84.368),
        "Z": (33.860, -84.360),
    }
    for node, (lat, lon) in coordinates.items():
        graph.add_node(node, y=lat, x=lon)
    for a, b, minutes in [("S1", "H1", 1), ("H1", "H2", 1), ("H2", "S2", 1), ("S1", "H3", 2), ("H3", "H4", 1)]:
        graph.add_edge(a, b, travel_time_seconds=minutes * 60.0)
        graph.add_edge(b, a, travel_time_seconds=minutes * 60.0)
    graph.add_edge("H1", "X", travel_time_seconds=60.0)
    return graph


@pytest.fixture(scope="module")
def times() -> NodeTimes:
    return NodeTimes.from_graph(_graph())


def _order(order_id, store_id, node, created, ready=None, deadline=None, latest=None, zone="zone-01") -> OrderState:
    ready = created + 5 if ready is None else ready
    deadline = created + 45 if deadline is None else deadline
    return OrderState(
        order_id=order_id,
        household_id=f"hh-{order_id}",
        store_id=store_id,
        store_node=STORE_NODES[store_id],
        household_node=node,
        zone_id=zone,
        created=created,
        ready=ready,
        deadline=deadline,
        latest=deadline + 60 if latest is None else latest,
    )


def _view(driver_id, node, strategy="dynamic_repositioning", stores=("store-a", "store-b"), busy=0.0, zone="zone-01"):
    return DriverView(
        index=0,
        driver_id=driver_id,
        strategy_id=strategy,
        node=node,
        home_node=node,
        returns_home=strategy == "store_anchored",
        eligible_store_ids=frozenset(stores),
        zone_id=zone,
        shift_end_minute=21 * 60.0,
        busy_minutes=busy,
    )


def _driver(driver_id, strategy, stores, home="store-a", locations=()) -> Driver:
    return Driver(
        driver_id=driver_id,
        strategy_id=strategy,
        state="off_shift",
        latitude=33.85,
        longitude=-84.37,
        shift_start_hour=8,
        shift_end_hour=21,
        capacity_orders=1,
        active_order_ids=(),
        home_id=home,
        home_latitude=33.85,
        home_longitude=-84.37,
        zone_id="zone-01",
        eligible_store_ids=stores,
        reposition_location_ids=locations,
        max_batch_orders=3,
    )


def _engine_settings(store_nodes=STORE_NODES) -> EngineSettings:
    return EngineSettings(
        epoch_minutes=2,
        round_settings=SETTINGS,
        time_limit_seconds=10,
        mip_rel_gap=0.0,
        reposition_weight=1.0,
        reposition_horizon_minutes=30,
        reposition_max_minutes=10,
        rate_per_household_day=0.01,
        households_by_store={store_id: 100 for store_id in store_nodes},
        hourly_weights=tuple([1.0] * 24),
        store_nodes=store_nodes,
        location_nodes={**store_nodes, "zone-01": "H4"},
    )


def _run(times, strategy, method, orders, drivers, nodes, repositioning=False):
    spec = RunSpec(f"test-{strategy}-{method}", "test", strategy, method, repositioning)
    output = run_dispatch(
        spec,
        [copy.copy(order) for order in orders],
        drivers,
        nodes,
        nodes,
        times,
        _engine_settings(),
    )
    lookup = {driver.driver_id: driver for driver in drivers}
    problems = check_run(output, times, lookup, 3, STORE_NODES)
    return output, problems


def test_best_route_matches_brute_force(times) -> None:
    stops = [Stop("a", "H4", 600, 700), Stop("b", "H2", 602, 700), Stop("c", "H1", 640, 700)]
    plan = best_route(times, "S1", 600.0, stops, 2.0)
    costs = []
    for order in itertools.permutations(stops):
        clock, position, late = 600.0, "S1", 0.0
        for stop in order:
            clock += times.time(position, stop.node)
            late += max(0.0, clock - stop.deadline)
            position = stop.node
        costs.append(clock - 600.0 + 2.0 * late)
    assert plan is not None
    assert plan.cost == pytest.approx(min(costs))


def test_best_route_respects_latest_time_and_missing_paths(times) -> None:
    tight = [Stop("a", "H4", 600, 603.5), Stop("b", "H2", 600, 700)]
    plan = best_route(times, "S1", 600.0, tight, 2.0)
    assert [stop.order_id for stop in plan.sequence] == ["a", "b"]
    assert best_route(times, "S1", 600.0, [Stop("a", "H4", 600, 602)], 2.0) is None
    assert best_route(times, "S1", 600.0, [Stop("a", "Z", 600, 700)], 2.0) is None
    assert best_route(times, "S1", 600.0, [Stop("a", "X", 600, 700)], 2.0, return_node="S1") is None
    with pytest.raises(ProjectError, match="one to three"):
        best_route(times, "S1", 600.0, [Stop(str(i), "H1", 600, 700) for i in range(4)], 2.0)


def _random_instance(seed: int, batching: bool):
    rng = np.random.default_rng(seed)
    size = 12
    minutes = rng.uniform(1.0, 10.0, (size, size))
    np.fill_diagonal(minutes, 0.0)
    nodes = [f"n{i}" for i in range(size)]
    table = NodeTimes(nodes, minutes, np.full((size, size), -1, dtype=np.int32), {})
    store_nodes = {"s0": "n0", "s1": "n1"}
    now = 600.0
    drivers = [
        replace(
            _view(f"d{i}", nodes[int(rng.integers(0, size))], stores=("s0", "s1"), busy=float(rng.uniform(0, 300))),
            index=i,
        )
        for i in range(int(rng.integers(2, 6)))
    ]
    orders = []
    for i in range(int(rng.integers(2, 8))):
        store_id = f"s{int(rng.integers(0, 2))}"
        deadline = now + float(rng.uniform(5, 30))
        orders.append(
            OrderState(
                order_id=f"o{i}",
                household_id=f"h{i}",
                store_id=store_id,
                store_node=store_nodes[store_id],
                household_node=nodes[int(rng.integers(2, size))],
                zone_id="zone-01",
                created=now - 5,
                ready=now + float(rng.uniform(0, 4)),
                deadline=deadline,
                latest=deadline + 60,
            )
        )
    bundles = store_bundles(orders, SETTINGS, batching)
    candidates = build_candidates(table, drivers, bundles, now, SETTINGS, store_nodes)
    backlog = {}
    for order in orders:
        backlog[order.store_id] = backlog.get(order.store_id, 0) + 1
    penalties = deferral_penalties(orders, backlog, SETTINGS, now, 2.0, table)
    return candidates, orders, drivers, penalties


@pytest.mark.parametrize("seed", range(10))
def test_milp_equals_hungarian_on_single_order_rounds(seed) -> None:
    candidates, orders, drivers, penalties = _random_instance(seed, batching=False)
    result = solve_milp(candidates, orders, drivers, penalties, time_limit_seconds=10, mip_rel_gap=0.0, check_assignment=True)
    assert result.status == "optimal"
    assert result.assignment_check_objective == pytest.approx(result.objective, abs=1e-6)


@pytest.mark.parametrize("seed", range(10))
def test_milp_batch_covers_each_order_once_and_each_driver_once(seed) -> None:
    candidates, orders, drivers, penalties = _random_instance(seed, batching=True)
    result = solve_milp(candidates, orders, drivers, penalties, time_limit_seconds=10, mip_rel_gap=0.0, check_assignment=False)
    assert result.status == "optimal"
    used = [candidate.driver.driver_id for candidate in result.chosen]
    covered = [order_id for candidate in result.chosen for order_id in candidate.order_ids]
    assert len(used) == len(set(used))
    assert len(covered) == len(set(covered))
    assert all(len(candidate.order_ids) <= 3 for candidate in result.chosen)
    assert all(len({order.store_id for order in orders if order.order_id in candidate.order_ids}) == 1 for candidate in result.chosen)
    expected = sum(candidate.cost for candidate in result.chosen) + sum(
        penalty for order_id, penalty in penalties.items() if order_id not in covered
    )
    assert result.objective == pytest.approx(expected, abs=1e-6)
    greedy = solve_greedy(
        [candidate for candidate in candidates if len(candidate.order_ids) == 1], orders, penalties
    )
    assert result.objective <= greedy.objective + 1e-6


def test_one_driver_takes_three_ready_orders_as_one_batch(times) -> None:
    orders = [_order(f"o{i}", "store-a", node, 600) for i, node in enumerate(["H1", "H2", "H3"])]
    drivers = [_view("d1", "S1")]
    candidates = build_candidates(times, drivers, store_bundles(orders, SETTINGS, True), 600.0, SETTINGS, STORE_NODES)
    penalties = deferral_penalties(orders, {"store-a": 3}, SETTINGS, 600.0, 2.0, times)
    result = solve_milp(candidates, orders, drivers, penalties, time_limit_seconds=10, mip_rel_gap=0.0, check_assignment=False)
    assert len(result.chosen) == 1
    assert sorted(result.chosen[0].order_ids) == ["o0", "o1", "o2"]


def test_greedy_gives_the_earliest_deadline_the_soonest_drop(times) -> None:
    urgent = _order("urgent", "store-a", "H1", 600, ready=600, deadline=610)
    relaxed = _order("relaxed", "store-a", "H3", 600, ready=600, deadline=640)
    drivers = [_view("near", "S1"), _view("far", "H4")]
    candidates = build_candidates(times, drivers, store_bundles([urgent, relaxed], SETTINGS, False), 600.0, SETTINGS)
    penalties = deferral_penalties([urgent, relaxed], {}, SETTINGS, 600.0, 2.0, times)
    result = solve_greedy(candidates, [urgent, relaxed], penalties)
    picks = {candidate.order_ids[0]: candidate.driver.driver_id for candidate in result.chosen}
    assert picks == {"urgent": "near", "relaxed": "far"}


def test_ineligible_and_unreachable_pairs_get_no_candidate(times) -> None:
    order_b = _order("b", "store-b", "H2", 600, ready=600)
    anchored = _view("anchored", "S1", strategy="store_anchored", stores=("store-a",))
    other_zone = _view("zone", "S1", strategy="zone_based", zone="zone-02")
    stranded_trip = _order("x", "store-a", "X", 600, ready=600)
    roaming = _view("roam", "S1")
    assert build_candidates(times, [anchored, other_zone], [(order_b,)], 600.0, SETTINGS, STORE_NODES) == []
    assert build_candidates(times, [roaming], [(stranded_trip,)], 600.0, SETTINGS, STORE_NODES) == []
    late = _order("late", "store-a", "H1", 600, ready=620)
    assert build_candidates(times, [roaming], [(late,)], 600.0, SETTINGS, STORE_NODES) == []


def test_deferral_penalty_grows_as_slack_runs_out(times) -> None:
    fresh = _order("fresh", "store-a", "H1", 600, ready=600, deadline=645, latest=705)
    urgent = _order("urgent", "store-a", "H1", 600, ready=600, deadline=600, latest=603)
    penalties = deferral_penalties([fresh, urgent], {}, SETTINGS, 600.0, 2.0, times)
    assert penalties["fresh"] == pytest.approx(240.0)
    assert penalties["urgent"] > 240.0 + 0.8 * 240.0


def test_store_anchored_replay_serves_only_its_store_and_returns_home(times) -> None:
    orders = [
        _order("a1", "store-a", "H2", 540),
        _order("b1", "store-b", "H1", 540),
        _order("early", "store-a", "H1", 300),
    ]
    drivers = [_driver("drv-a", "store_anchored", ("store-a",))]
    output, problems = _run(times, "store_anchored", "milp_single", orders, drivers, {"drv-a": "S1"})
    assert problems == []
    status = {order.order_id: (order.status, order.unserved_reason) for order in output.orders}
    assert status["a1"] == ("delivered", "")
    assert status["b1"] == ("unserved", "deadline_passed")
    assert status["early"] == ("unserved", "outside_driver_shifts")
    assert all(trip["end_node"] == "S1" for trip in output.trips)


def test_batch_replay_waits_for_readiness_and_uses_one_trip(times) -> None:
    orders = [_order(f"o{i}", "store-a", node, 540, ready=560) for i, node in enumerate(["H1", "H2", "H4"])]
    drivers = [_driver("drv-a", "store_anchored", ("store-a",))]
    output, problems = _run(times, "store_anchored", "milp_batch", orders, drivers, {"drv-a": "S1"})
    assert problems == []
    assert [trip["batch_size"] for trip in output.trips] == [3]
    for order in output.orders:
        assert order.status == "delivered"
        assert order.dispatch_time >= order.ready - SETTINGS.lookahead_minutes - 1e-9
        assert order.pickup_time >= order.ready - 1e-9


def test_dynamic_driver_is_never_left_where_no_store_is_reachable(times) -> None:
    orders = [_order("x", "store-a", "X", 540), _order("ok", "store-a", "H1", 540)]
    drivers = [_driver("drv-d", "dynamic_repositioning", ("store-a", "store-b"), locations=("store-a", "zone-01"))]
    output, problems = _run(times, "dynamic_repositioning", "greedy_single", orders, drivers, {"drv-d": "S1"})
    assert problems == []
    status = {order.order_id: order.status for order in output.orders}
    assert status == {"x": "unserved", "ok": "delivered"}
    assert all(trip["end_node"] != "X" for trip in output.trips)


def test_feasibility_check_catches_overlapping_trips(times) -> None:
    orders = [_order("o1", "store-a", "H2", 540), _order("o2", "store-a", "H4", 600)]
    drivers = [_driver("drv-a", "store_anchored", ("store-a",))]
    output, problems = _run(times, "store_anchored", "milp_single", orders, drivers, {"drv-a": "S1"})
    assert problems == [] and len(output.trips) == 2
    output.trips[1]["start_minute"] = output.trips[0]["start_minute"]
    found = check_run(output, times, {"drv-a": drivers[0]}, 3, STORE_NODES)
    assert any("before" in problem for problem in found)


def test_shortage_probability_values() -> None:
    assert shortage_probability(0.0, 0) == 0.0
    assert shortage_probability(1.0, 0) == pytest.approx(1 - math.exp(-1))
    assert shortage_probability(2.0, 1) == pytest.approx(1 - 3 * math.exp(-2))
    with pytest.raises(ProjectError):
        shortage_probability(-1.0, 0)


def test_reposition_moves_only_when_saving_exceeds_travel_cost(times) -> None:
    idle = [
        {
            "driver_id": "drv-d",
            "node": "H4",
            "candidates": {"store-a": "S1"},
            "eligible_store_ids": {"store-a"},
            "shift_end_minute": 1260.0,
        }
    ]
    kwargs = {"max_minutes": 10, "now": 600.0}
    expected = {"store-a": 3.0}
    moved = choose_repositions(times, idle, expected, {"store-a": "S1"}, reposition_weight=0.5, **kwargs)
    assert [(item.target_id, item.travel_minutes) for item in moved] == [("store-a", pytest.approx(3.0))]
    assert choose_repositions(times, idle, expected, {"store-a": "S1"}, reposition_weight=1.0, **kwargs) == []
    assert choose_repositions(times, idle, expected, {"store-a": "S1"}, reposition_weight=0.5, max_minutes=2, now=600.0) == []
