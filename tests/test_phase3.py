"""Phase 3 allocation, attributes, and order generation."""

from pathlib import Path

import geopandas as gpd
import pytest
from shapely.geometry import box

from demand.allocation import allocate_expected, largest_remainder
from demand.attributes import SIZE_PARTS, VEHICLE_PARTS, income_band, margin_labels
from demand.households import build_household_frame
from demand.orders import generate_orders, lognormal_mu_sigma, pick_time_minutes
from demand.randomness import seeded_generator
from visualization.charts import write_grouped_bar_html

BREAKS = (50000, 100000, 150000, 200000)


def test_largest_remainder_preserves_the_rounded_total() -> None:
    assert allocate_expected([10.2, 4.8]) == [10, 5]
    assert largest_remainder([1, 3], 4) == [1, 3]
    assert sum(allocate_expected([0.1, 0.1])) == 0


def test_income_band_uses_the_block_group_median_and_keeps_missing_values() -> None:
    assert income_band(80000, "reported", BREAKS)[0] == "50000_to_99999"
    assert income_band(200000, "reported", BREAKS)[0] == "200000_or_more"
    band, basis, status = income_band(None, "not_available", BREAKS)
    assert band == "unavailable"
    assert basis == "unavailable"
    assert status == "not_available"


def test_margin_labels_follow_the_census_cells() -> None:
    row = {f"{column}_parsed": 0.0 for _label, columns in SIZE_PARTS for column in columns}
    row.update({f"{column}_status": "reported" for _label, columns in SIZE_PARTS for column in columns})
    row["B11016_E010_parsed"] = 8
    row["B11016_E003_parsed"] = 2
    labels, status = margin_labels(row, SIZE_PARTS, 5)
    assert status == "reported"
    assert labels.count("1") == 4
    assert labels.count("2") == 1
    row["B11016_E010_status"] = "not_available"
    labels, status = margin_labels(row, SIZE_PARTS, 5)
    assert status == "incomplete_census_distribution"
    assert labels == ["", "", "", "", ""]


def test_pick_time_and_lognormal_mean() -> None:
    import math

    assert pick_time_minutes(4, 0.6, 8) == pytest.approx(8.8)
    mu, sigma = lognormal_mu_sigma(45, 0.25)
    assert math.exp(mu + 0.5 * sigma**2) == pytest.approx(45)


def test_order_draws_repeat_for_the_same_seed() -> None:
    import pandas as pd

    households = pd.DataFrame(
        {"household_id": ["hh-000001", "hh-000002"], "demand_weight": [1.0, 1.0]}
    )
    kwargs = dict(
        scenario="low",
        mean_orders=0.5,
        item_mean=8,
        basket_mean=28,
        basket_cv=0.25,
        pick_base_minutes=4,
        pick_minutes_per_item=0.6,
        hourly_weights=tuple([1.0] * 24),
        operating_day="2026-11-30",
        timestamp_basis="local_operating_day",
        peak_hours=(17, 18, 19),
        priority_peak="peak",
        priority_standard="standard",
        random_seed=20261130,
        seed_offset=1,
    )
    first = generate_orders(households, **kwargs)
    second = generate_orders(households, **kwargs)
    assert first.to_csv(index=False) == second.to_csv(index=False)
    assert first["data_class"].eq("synthetic").all()
    assert first["assigned_store_id"].eq("").all()
    assert first["item_count"].ge(1).all()


def test_seed_offsets_do_not_share_a_stream() -> None:
    first = seeded_generator(5, 1).integers(0, 1000, size=3)
    second = seeded_generator(5, 1).integers(0, 1000, size=3)
    other = seeded_generator(5, 2).integers(0, 1000, size=3)
    assert list(first) == list(second)
    assert list(first) != list(other)


def test_households_follow_the_block_group_total_and_building(tmp_path: Path) -> None:
    square = box(-84.380, 33.840, -84.370, 33.850)
    building = box(-84.376, 33.844, -84.374, 33.846)
    columns = {}
    for parts in (SIZE_PARTS, VEHICLE_PARTS):
        for _label, cells in parts:
            for cell in cells:
                columns[f"{cell}_parsed"] = 0.0
                columns[f"{cell}_status"] = "reported"
    columns.update(
        {
            "block_group_geoid": "131210000001",
            "B11001_E001_parsed": 10.0,
            "B11001_E001_status": "reported",
            "B19013_E001_parsed": 80000.0,
            "B19013_E001_status": "reported",
            "B11016_E010_parsed": 10.0,
            "B25044_E003_parsed": 10.0,
        }
    )
    block_groups = gpd.GeoDataFrame([columns], geometry=[square], crs="EPSG:4326")
    buildings = gpd.GeoDataFrame(
        [{"osmid": "10", "block_group_geoid": "131210000001"}],
        geometry=[building],
        crs="EPSG:4326",
    )
    frame = build_household_frame(
        block_groups,
        buildings,
        square,
        analysis_crs="EPSG:32616",
        income_breaks=BREAKS,
        minimum_building_area_m2=1,
        placement_attempts=30,
        demand_weight_rule="uniform_one",
        random_seed=11,
        seed_offset=0,
    )
    assert len(frame) == 10
    assert frame["demand_weight"].eq(1.0).all()
    assert frame["placement_method"].eq("residential_building").all()
    assert frame["household_size"].eq(1).all()
    assert frame["vehicle_availability"].eq("none").all()
    assert frame["income_band"].eq("50000_to_99999").all()
    assert frame["data_class"].eq("synthetic").all()
    again = build_household_frame(
        block_groups,
        buildings,
        square,
        analysis_crs="EPSG:32616",
        income_breaks=BREAKS,
        minimum_building_area_m2=1,
        placement_attempts=30,
        demand_weight_rule="uniform_one",
        random_seed=11,
        seed_offset=0,
    )
    assert frame.to_csv(index=False) == again.to_csv(index=False)


def test_chart_html_contains_the_title(tmp_path: Path) -> None:
    destination = tmp_path / "chart.html"
    write_grouped_bar_html(
        destination,
        title="Synthetic orders by hour",
        categories=["00", "01"],
        series=[("low", [1, 2], "#333333")],
        y_label="Orders",
        note="Not observed demand.",
    )
    text = destination.read_text(encoding="utf-8")
    assert "Synthetic orders by hour" in text
    assert "Not observed demand." in text
