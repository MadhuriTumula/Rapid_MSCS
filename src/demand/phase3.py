"""Run Phase 3: synthetic households and three order scenarios.

Execute from the repository root:

    .venv/bin/python -m demand.phase3
"""

import sys
import time
from pathlib import Path

import geopandas as gpd
import pandas as pd

from demand.households import build_household_frame
from demand.orders import generate_orders
from gis.study_area import read_study_geometry
from utils.config import load_project
from utils.exceptions import ProjectError
from utils.logging import configure_logging
from visualization.charts import write_grouped_bar_html
from visualization.demand_maps import write_demand_map

SCENARIO_COLORS = {
    "low": "#5d6d7e",
    "medium": "#1a5276",
    "high": "#b03a2e",
}


def run_phase3(project_root: Path | None = None) -> dict[str, object]:
    """Generate households and orders twice and keep the result only if they match."""
    started = time.perf_counter()
    config = load_project(project_root)
    logger = configure_logging(config.project_root)
    geography = config.geography.resolved_outputs(config.project_root)
    outputs = config.demand.resolved_outputs(config.project_root)
    study = read_study_geometry(config.study_area.boundary_path)
    block_groups = gpd.read_file(geography["block_groups"])
    buildings = gpd.read_file(geography["residential_buildings"])
    stores = gpd.read_file(config.study_area.outputs.resolved(config.project_root)["stores_cleaned"])
    households = _repeatable_households(block_groups, buildings, study, config)
    orders = _repeatable_orders(households, config)
    _validate(households, orders, config.demand.scenario_names)
    _write_households(households, outputs["households_csv"], outputs["households_geojson"])
    outputs["orders_csv"].parent.mkdir(parents=True, exist_ok=True)
    orders.to_csv(outputs["orders_csv"], index=False)
    summary = _summary(households, orders, config, time.perf_counter() - started)
    summary_path = outputs["demand_summary"]
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary.to_csv(summary_path, index=False)
    write_demand_map(households, block_groups, stores, study, outputs["demand_map"])
    _write_hourly_chart(orders, outputs["hourly_chart"])
    logger.info(
        "Phase 3 households=%s orders=%s unplaced=%s",
        len(households),
        len(orders),
        households.attrs.get("unplaced_households", 0),
    )
    return {
        "households": len(households),
        "orders": len(orders),
        "unplaced_households": int(households.attrs.get("unplaced_households", 0)),
        "building_households": int((households["placement_method"] == "residential_building").sum()),
        "fallback_households": int((households["placement_method"] != "residential_building").sum()),
        "runtime_seconds": round(time.perf_counter() - started, 2),
    }


def _repeatable_households(block_groups, buildings, study, config) -> pd.DataFrame:
    def build() -> pd.DataFrame:
        return build_household_frame(
            block_groups,
            buildings,
            study,
            analysis_crs=config.study_area.analysis_crs,
            income_breaks=config.demand.households.income_band_breaks_usd,
            minimum_building_area_m2=config.demand.households.minimum_building_area_m2,
            placement_attempts=config.demand.households.placement_attempts,
            demand_weight_rule=config.demand.households.demand_weight_rule,
            random_seed=config.demand.random_seed,
            seed_offset=config.demand.seed_offsets.household_points,
        )

    first = build()
    second = build()
    if first.to_csv(index=False) != second.to_csv(index=False):
        raise ProjectError("household generation changed between two runs with the same seed")
    second_attrs = dict(second.attrs)
    first.attrs.update(second_attrs)
    return first


def _repeatable_orders(households: pd.DataFrame, config) -> pd.DataFrame:
    def build() -> pd.DataFrame:
        frames = []
        for scenario in config.demand.scenario_names:
            frames.append(
                generate_orders(
                    households,
                    scenario=scenario,
                    mean_orders=config.demand.scenario_value("mean_orders_per_scenario", scenario),
                    item_mean=config.demand.scenario_value("item_count", scenario),
                    basket_mean=config.demand.scenario_value("basket_value_usd", scenario),
                    basket_cv=config.demand.orders.basket_cv,
                    pick_base_minutes=config.demand.orders.pick_base_minutes,
                    pick_minutes_per_item=config.demand.orders.pick_minutes_per_item,
                    hourly_weights=config.demand.hourly_arrival_weights,
                    operating_day=config.demand.orders.operating_day,
                    timestamp_basis=config.demand.orders.timestamp_basis,
                    peak_hours=config.demand.orders.peak_hours,
                    priority_peak=config.demand.orders.priority_peak,
                    priority_standard=config.demand.orders.priority_standard,
                    random_seed=config.demand.random_seed,
                    seed_offset=config.demand.order_seed_offset(scenario),
                )
            )
        return pd.concat(frames, ignore_index=True)

    first = build()
    second = build()
    if first.to_csv(index=False) != second.to_csv(index=False):
        raise ProjectError("order generation changed between two runs with the same seed")
    return first


def _validate(households: pd.DataFrame, orders: pd.DataFrame, scenarios: tuple[str, ...]) -> None:
    if households.empty:
        raise ProjectError("no synthetic households were generated")
    if households["household_id"].duplicated().any():
        raise ProjectError("household ids are not unique")
    if not households["demand_weight"].eq(1.0).all():
        raise ProjectError("demand_weight must stay 1 under the uniform rule")
    if not households["data_class"].eq("synthetic").all():
        raise ProjectError("household rows must be labeled synthetic")
    if not households["latitude"].between(-90, 90).all() or not households["longitude"].between(-180, 180).all():
        raise ProjectError("a household coordinate is outside the valid range")
    known = set(households["household_id"])
    if not orders.empty:
        if orders["order_id"].duplicated().any():
            raise ProjectError("order ids are not unique")
        if not set(orders["household_id"]).issubset(known):
            raise ProjectError("an order references a household that was not generated")
        if not orders["data_class"].eq("synthetic").all():
            raise ProjectError("order rows must be labeled synthetic")
        if orders["assigned_store_id"].ne("").any():
            raise ProjectError("Phase 3 must leave store assignment blank")
        unknown = set(orders["demand_scenario"]) - set(scenarios)
        if unknown:
            raise ProjectError(f"unexpected demand scenarios: {sorted(unknown)}")


def _write_households(households: pd.DataFrame, csv_path: Path, geojson_path: Path) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    households.to_csv(csv_path, index=False)
    geojson_path.parent.mkdir(parents=True, exist_ok=True)
    frame = gpd.GeoDataFrame(
        households,
        geometry=gpd.points_from_xy(households["longitude"], households["latitude"]),
        crs="EPSG:4326",
    )
    frame.to_file(geojson_path, driver="GeoJSON")


def _summary(households: pd.DataFrame, orders: pd.DataFrame, config, elapsed: float) -> pd.DataFrame:
    rows = [
        _metric(
            "household_generation",
            "all",
            "synthetic_households",
            len(households),
            "Area-weighted ACS household counts placed inside the study area.",
            "synthetic",
        ),
        _metric(
            "household_generation",
            "all",
            "allocated_households",
            households.attrs.get("allocated_households", ""),
            "Rounded area-weighted total before any household that had no geometry was left unplaced.",
            "estimated_value",
        ),
        _metric(
            "household_generation",
            "all",
            "unplaced_households",
            households.attrs.get("unplaced_households", 0),
            "Allocated households with no usable polygon inside the study area.",
            "synthetic",
        ),
        _metric(
            "household_generation",
            "all",
            "area_weighted_expected_households",
            round(float(households.attrs.get("area_weighted_expected", 0)), 4),
            "Sum of census households times the land-area share inside the study polygon.",
            "estimated_value",
        ),
        _metric(
            "household_generation",
            "all",
            "households_on_residential_buildings",
            int((households["placement_method"] == "residential_building").sum()),
            "Points sampled inside a residential footprint.",
            "synthetic",
        ),
        _metric(
            "household_generation",
            "all",
            "households_without_residential_building",
            int((households["placement_method"] != "residential_building").sum()),
            "Points sampled in the block-group intersection because no residential footprint was available.",
            "synthetic",
        ),
        _metric(
            "household_generation",
            "all",
            "representative_point_samples",
            int((households["point_sample"] == "representative_point").sum()),
            "Polygons where random sampling missed the interior and the interior point was used.",
            "synthetic",
        ),
        _metric(
            "household_generation",
            "all",
            "income_unavailable_households",
            int((households["income_band"] == "unavailable").sum()),
            "Block-group median income was not a reported ACS value.",
            "synthetic",
        ),
        _metric(
            "household_generation",
            "all",
            "runtime_seconds",
            round(elapsed, 2),
            "Wall time for generation, the repeatability check, and writing.",
            "derived",
        ),
    ]
    household_count = len(households)
    for scenario in config.demand.scenario_names:
        subset = orders[orders["demand_scenario"] == scenario] if not orders.empty else orders
        mean_orders = config.demand.scenario_value("mean_orders_per_scenario", scenario)
        rows.append(
            _metric(
                "scenario",
                scenario,
                "orders",
                0 if subset is None or subset.empty else len(subset),
                "Realized Poisson draws. Not observed orders.",
                "synthetic",
            )
        )
        rows.append(
            _metric(
                "scenario",
                scenario,
                "expected_orders",
                round(household_count * mean_orders, 4),
                "Households times the configured mean orders per household.",
                "assumed_input",
            )
        )
        rows.append(
            _metric(
                "scenario",
                scenario,
                "mean_basket_usd",
                "" if subset.empty else round(float(subset["basket_value"].mean()), 2),
                "Mean of the synthetic lognormal baskets.",
                "synthetic",
            )
        )
        rows.append(
            _metric(
                "scenario",
                scenario,
                "mean_item_count",
                "" if subset.empty else round(float(subset["item_count"].mean()), 3),
                "Mean of the synthetic item counts.",
                "synthetic",
            )
        )
        rows.append(
            _metric(
                "scenario",
                scenario,
                "mean_pick_time_minutes",
                "" if subset.empty else round(float(subset["estimated_pick_time"].mean()), 3),
                "Mean of base minutes plus minutes per item.",
                "synthetic",
            )
        )
        rows.append(
            _metric(
                "scenario",
                scenario,
                "peak_orders",
                0 if subset.empty else int(subset["priority"].eq(config.demand.orders.priority_peak).sum()),
                "Orders whose hour is in the configured peak hours.",
                "synthetic",
            )
        )
    return pd.DataFrame(rows)


def _metric(record_type, scenario, metric, value, note, data_class) -> dict[str, object]:
    return {
        "record_type": record_type,
        "scenario": scenario,
        "metric": metric,
        "value": value,
        "note": note,
        "data_class": data_class,
    }


def _write_hourly_chart(orders: pd.DataFrame, destination: Path) -> None:
    hours = [f"{hour:02d}" for hour in range(24)]
    series = []
    for scenario, color in SCENARIO_COLORS.items():
        if orders.empty:
            counts = [0] * 24
        else:
            subset = orders[orders["demand_scenario"] == scenario]
            hour_values = subset["order_timestamp"].str[11:13]
            tally = hour_values.value_counts()
            counts = [int(tally.get(f"{hour:02d}", 0)) for hour in range(24)]
        series.append((scenario, counts, color))
    write_grouped_bar_html(
        destination,
        title="Synthetic orders by hour",
        categories=hours,
        series=series,
        y_label="Orders",
        note=(
            "Each household draws a Poisson number of orders, and each order's hour "
            "is drawn from the configured weights. This is not observed retailer demand."
        ),
    )


def main(argv: list[str] | None = None) -> None:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments:
        raise SystemExit(f"Unknown arguments: {arguments}")
    summary = run_phase3()
    print(
        "Phase 3 households: "
        f"{summary['households']} "
        f"({summary['building_households']} on residential buildings, "
        f"{summary['fallback_households']} without a residential footprint)."
    )
    print(f"Synthetic orders across three scenarios: {summary['orders']}.")
    print(f"Runtime seconds: {summary['runtime_seconds']}.")


if __name__ == "__main__":
    main()
