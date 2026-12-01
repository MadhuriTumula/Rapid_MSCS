"""Phase 7 discrete-event simulation: event order, resources, shifts, and seeds."""

import copy
import dataclasses

import networkx as nx
import pytest

from optimization.dispatch_engine import EngineSettings
from optimization.dispatch_model import OrderState, RoundSettings
from optimization.node_times import NodeTimes
from simulation.driver_state_model import Driver
from simulation.fulfillment import ORDER_SEQUENCE, SimOrder, SimSettings, SimSpec, check_simulation, simulate
from simulation.phase7 import _durations, _with_overrides
from utils.config import load_project
from utils.exceptions import ConfigurationError, ProjectError
from utils.simulation_config import StoreOperations

STORE_NODES = {"store-a": "S1", "store-b": "S2"}
ROUND = RoundSettings(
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


@pytest.fixture(scope="module")
def times() -> NodeTimes:
    graph = nx.MultiDiGraph()
    coordinates = {
        "S1": (33.850, -84.370),
        "H1": (33.851, -84.369),
        "H2": (33.852, -84.368),
        "S2": (33.853, -84.367),
        "H3": (33.849, -84.371),
    }
    for node, (lat, lon) in coordinates.items():
        graph.add_node(node, y=lat, x=lon)
    for a, b, minutes in [("S1", "H1", 1), ("H1", "H2", 1), ("H2", "S2", 1), ("S1", "H3", 2)]:
        graph.add_edge(a, b, travel_time_seconds=minutes * 60.0, length=minutes * 500.0)
        graph.add_edge(b, a, travel_time_seconds=minutes * 60.0, length=minutes * 500.0)
    return NodeTimes.from_graph(graph)


def _ops(**overrides) -> StoreOperations:
    values = {
        "pickers_per_store": 2,
        "picker_start_hour": 8,
        "picker_end_hour": 21,
        "pick_time_cv": 0.25,
        "pack_minutes_mean": 2.0,
        "pack_minutes_cv": 0.25,
        "staging_slots_per_store": 10,
    }
    values.update(overrides)
    return StoreOperations(**values)


def _settings(ops=None, start=0.0, end=1440.0) -> SimSettings:
    engine = EngineSettings(
        epoch_minutes=2,
        round_settings=ROUND,
        time_limit_seconds=10,
        mip_rel_gap=0.0,
        reposition_weight=1.0,
        reposition_horizon_minutes=30,
        reposition_max_minutes=10,
        rate_per_household_day=0.01,
        households_by_store={"store-a": 100, "store-b": 100},
        hourly_weights=tuple([1.0] * 24),
        store_nodes=STORE_NODES,
        location_nodes={**STORE_NODES, "zone-01": "H3"},
    )
    return SimSettings(engine=engine, store_operations=ops or _ops(), start_minute=start, end_minute=end, sla_minutes=45)


def _driver(driver_id="drv-a", strategy="store_anchored", stores=("store-a",), start=8, end=21, locations=()) -> Driver:
    return Driver(
        driver_id=driver_id,
        strategy_id=strategy,
        state="off_shift",
        latitude=33.85,
        longitude=-84.37,
        shift_start_hour=start,
        shift_end_hour=end,
        capacity_orders=1,
        active_order_ids=(),
        home_id="store-a",
        home_latitude=33.85,
        home_longitude=-84.37,
        zone_id="zone-01",
        eligible_store_ids=stores,
        reposition_location_ids=locations,
        max_batch_orders=3,
    )


def _order(order_id, created, node="H1", store="store-a", pick=8.0, pack=2.0, estimate=8.0) -> SimOrder:
    state = OrderState(
        order_id=order_id,
        household_id=f"hh-{order_id}",
        store_id=store,
        store_node=STORE_NODES[store],
        household_node=node,
        zone_id="zone-01",
        created=created,
        ready=created + estimate,
        deadline=created + 45,
        latest=created + 105,
    )
    return SimOrder(state=state, estimated_pick=estimate, pick_minutes=pick, pack_minutes=pack)


def _run(times, orders, drivers=None, settings=None, strategy="store_anchored"):
    drivers = drivers or [_driver(strategy=strategy)]
    nodes = {driver.driver_id: "S1" for driver in drivers}
    spec = SimSpec(f"test-{strategy}", "test", strategy, 1, "milp_batch", "test", "0/0", "0/0")
    output = simulate(spec, [copy.deepcopy(order) for order in orders], drivers, nodes, nodes, times, settings or _settings())
    return output, check_simulation(output, 3)


def _events(output, order_id):
    return [event for event in output.events if event["order_id"] == order_id]


def test_delivered_orders_follow_the_full_event_sequence(times) -> None:
    orders = [_order("o1", 540), _order("o2", 545, node="H3"), _order("o3", 600, node="H2")]
    output, problems = _run(times, orders)
    assert problems == []
    for order in output.orders:
        assert order.phase == "delivered"
        names = [event["event"] for event in _events(output, order.state.order_id) if event["event"] in ORDER_SEQUENCE]
        assert names == list(ORDER_SEQUENCE)
        minutes = [event["minute"] for event in _events(output, order.state.order_id)]
        assert minutes == sorted(minutes)
    first = {event["event"]: event["minute"] for event in _events(output, "o1")}
    assert first["pick_completed"] - first["pick_started"] == pytest.approx(8.0)
    assert first["pack_completed"] - first["pack_started"] == pytest.approx(2.0)


def test_one_picker_picks_one_order_at_a_time(times) -> None:
    orders = [_order(f"o{i}", 540) for i in range(3)]
    output, problems = _run(times, orders, settings=_settings(_ops(pickers_per_store=1)))
    assert problems == []
    spans = sorted(
        (
            {event["event"]: event["minute"] for event in _events(output, order.state.order_id)}
            for order in output.orders
        ),
        key=lambda item: item["pick_started"],
    )
    for earlier, later in zip(spans, spans[1:]):
        assert later["pick_started"] >= earlier["staged"] - 1e-9
    assert spans[-1]["pick_started"] == pytest.approx(540 + 2 * 10.0)


def test_full_staging_blocks_the_picker_until_a_driver_collects(times) -> None:
    orders = [_order("o1", 480, pick=5, pack=1), _order("o2", 480, pick=5, pack=1)]
    late_driver = [_driver(start=9)]
    output, problems = _run(times, orders, drivers=late_driver, settings=_settings(_ops(staging_slots_per_store=1)))
    assert problems == []
    events = {order.state.order_id: {e["event"]: e["minute"] for e in _events(output, order.state.order_id)} for order in output.orders}
    first, second = sorted(events.values(), key=lambda item: item["staged"])
    assert first["staged"] == pytest.approx(486)
    assert second["staged"] >= first["collected"] - 1e-9
    assert second["staged"] >= 540 - 1e-9
    assert output.stores["store-a"].staging_blocked_minutes > 50


def test_store_hours_shape_picking_and_unserved_reasons(times) -> None:
    orders = [
        _order("before_open", 470),
        _order("after_close", 21 * 60 + 5),
        _order("too_early", 300),
    ]
    output, problems = _run(times, orders)
    assert problems == []
    status = {order.state.order_id: (order.phase, order.reason) for order in output.orders}
    assert status["before_open"][0] == "delivered"
    assert status["after_close"] == ("unserved", "outside_store_hours")
    assert status["too_early"] == ("unserved", "outside_store_hours")
    assert output.orders[0].times["pick_started"] == pytest.approx(480)


def test_orders_queued_at_close_are_not_picked(times) -> None:
    orders = [_order(f"o{i}", 1255, pick=20, estimate=20) for i in range(3)]
    output, problems = _run(times, orders, settings=_settings(_ops(pickers_per_store=1)))
    assert problems == []
    reasons = sorted(order.reason for order in output.orders)
    assert reasons.count("store_closed_before_picking") == 2
    store = output.stores["store-a"]
    assert store.picker_busy_minutes == pytest.approx(5.0)
    assert store.picker_minutes_after_close == pytest.approx(17.0)


def test_drivers_are_never_assigned_off_shift_and_end_their_shift(times) -> None:
    orders = [_order("early", 470), _order("late", 1250, node="H2")]
    drivers = [_driver(start=9, end=20)]
    output, problems = _run(times, orders, drivers=drivers)
    assert problems == []
    assigned = [event["minute"] for event in output.events if event["event"] == "driver_assigned"]
    assert assigned and all(540 <= minute < 1200 for minute in assigned)
    assert output.drivers[0].driver.state == "off_shift"
    late = next(order for order in output.orders if order.state.order_id == "late")
    assert (late.phase, late.reason) == ("unserved", "driver_shifts_ended")


def test_period_end_closes_open_orders(times) -> None:
    orders = [_order("o1", 600, pick=30, estimate=30)]
    output, problems = _run(times, orders, settings=_settings(start=540, end=620))
    assert problems == []
    assert (output.orders[0].phase, output.orders[0].reason) == ("unserved", "simulation_period_ended")
    assert output.drivers[0].ended_at == pytest.approx(620)


def test_dynamic_and_zone_runs_pass_the_same_checks(times) -> None:
    orders = [_order(f"o{i}", 540 + 3 * i, node=node) for i, node in enumerate(["H1", "H2", "H3", "H1"])]
    zone = [_driver("drv-z", "zone_based", ("store-a", "store-b"))]
    dynamic = [_driver("drv-d", "dynamic_repositioning", ("store-a", "store-b"), locations=("store-a", "store-b", "zone-01"))]
    for strategy, fleet in (("zone_based", zone), ("dynamic_repositioning", dynamic)):
        output, problems = _run(times, orders, drivers=fleet, strategy=strategy)
        assert problems == []
        assert all(order.phase == "delivered" for order in output.orders)


def test_same_inputs_give_identical_event_logs(times) -> None:
    orders = [_order(f"o{i}", 540 + i, node=node) for i, node in enumerate(["H1", "H2", "H3"])]
    first, _ = _run(times, orders)
    second, _ = _run(times, orders)
    assert first.events == second.events


def test_checker_catches_broken_sequences_and_overfull_pickers(times) -> None:
    orders = [_order("o1", 540), _order("o2", 540)]
    output, problems = _run(times, orders, settings=_settings(_ops(pickers_per_store=1)))
    assert problems == []
    events = output.events
    swapped = dataclasses.replace(output, events=copy.deepcopy(events))
    positions = [index for index, event in enumerate(events) if event["order_id"] == "o1" and event["event"] in {"pick_started", "pick_completed"}]
    a, b = positions
    swapped.events[a]["event"], swapped.events[b]["event"] = swapped.events[b]["event"], swapped.events[a]["event"]
    assert any("out of order" in problem for problem in check_simulation(swapped, 3))
    crowded = dataclasses.replace(output, events=copy.deepcopy(events))
    second_start = next(event for event in crowded.events if event["order_id"] == "o2" and event["event"] == "pick_started")
    second_start["minute"] = 540.0
    assert any("more than 1 pickers" in problem for problem in check_simulation(crowded, 3))


def test_duration_draws_repeat_for_a_seed() -> None:
    config = load_project()
    base = [_order(f"o{i}", 540 + i).state for i in range(5)]
    first, label = _durations(config, config.simulation, base, 0, 2)
    second, _ = _durations(config, config.simulation, base, 0, 2)
    other, other_label = _durations(config, config.simulation, base, 0, 3)
    assert first == second
    assert first != other and label != other_label
    assert all(pick > 0 and pack > 0 for _estimate, pick, pack in first.values())


def test_period_overrides_are_checked() -> None:
    sim = load_project().simulation
    shorter = _with_overrides(sim, ("medium",), 2, 16, 4)
    assert (shorter.start_minute, shorter.end_minute, shorter.replications) == (960, 1200, 2)
    with pytest.raises(ProjectError):
        _with_overrides(sim, None, None, 22, 4)


def _rewrite_simulation(project_copy, mutate) -> None:
    import yaml

    path = project_copy / "config" / "simulation.yaml"
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    mutate(loaded)
    path.write_text(yaml.safe_dump(loaded, sort_keys=False), encoding="utf-8")


@pytest.mark.parametrize(
    "mutate",
    [
        lambda data: data["store_operations"].update(pickers_per_store=0),
        lambda data: data["store_operations"].update(staging_slots_per_store=0),
        lambda data: data.update(start_hour=20, horizon_hours=6),
        lambda data: data["outputs"].update(simulation_events="results/tables/events.csv"),
    ],
)
def test_invalid_simulation_settings_are_rejected(project_copy, mutate) -> None:
    _rewrite_simulation(project_copy, mutate)
    with pytest.raises(ConfigurationError):
        load_project(project_copy)


def test_simulation_settings_are_assumed_inputs() -> None:
    sim = load_project().simulation
    assert sim.data_class.value == "assumed_input"
    assert dataclasses.asdict(sim.store_operations)["pickers_per_store"] == 2
