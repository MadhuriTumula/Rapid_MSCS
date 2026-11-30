"""Place synthetic households on residential buildings and census margins.

The household count in a block group is the ACS household estimate times the
share of that block group's land area inside the study polygon. Points are
sampled inside a residential footprint clipped to the study area when one
exists. A block group with households but no residential footprint uses a
random point in the study-area intersection, not the block-group centroid.
"""

import math
from collections import defaultdict

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely import make_valid
from shapely.geometry import Point
from shapely.geometry.base import BaseGeometry
from shapely.prepared import prep

from demand.allocation import allocate_expected, largest_remainder
from demand.attributes import (
    SIZE_PARTS,
    VEHICLE_PARTS,
    household_size_value,
    income_band,
    margin_labels,
)
from demand.randomness import seeded_generator
from utils.exceptions import ProjectError

STORAGE_CRS = "EPSG:4326"
HOUSEHOLD_COLUMNS = (
    "household_id",
    "latitude",
    "longitude",
    "block_group",
    "household_size",
    "household_size_label",
    "household_size_status",
    "income_band",
    "income_basis",
    "income_status",
    "vehicle_availability",
    "vehicle_status",
    "demand_weight",
    "demand_weight_rule",
    "placement_method",
    "point_sample",
    "building_osm_id",
    "area_fraction",
    "census_households",
    "area_weighted_expected_households",
    "synthetic_households_in_block_group",
    "random_seed",
    "data_class",
    "storage_crs",
    "inside_study_area",
)
REQUIRED_HOUSEHOLD_COLUMNS = (
    "household_id",
    "latitude",
    "longitude",
    "block_group",
    "household_size",
    "income_band",
    "vehicle_availability",
    "demand_weight",
    "data_class",
)


def build_household_frame(
    block_groups: gpd.GeoDataFrame,
    buildings: gpd.GeoDataFrame,
    study: BaseGeometry,
    *,
    analysis_crs: str,
    income_breaks: tuple[float, ...],
    minimum_building_area_m2: float,
    placement_attempts: int,
    demand_weight_rule: str,
    random_seed: int,
    seed_offset: int,
) -> pd.DataFrame:
    """Return one row per synthetic household. The same seed repeats the file."""
    if demand_weight_rule != "uniform_one":
        raise ProjectError("only the uniform demand weight is implemented")
    if "block_group_geoid" not in block_groups.columns:
        raise ProjectError("block groups have no block_group_geoid column")
    prepared = _prepare_block_groups(block_groups, study, analysis_crs)
    geoids = [row["block_group_geoid"] for row in prepared]
    if len(set(geoids)) != len(geoids):
        raise ProjectError("block group GEOIDs are not unique")
    expected = [
        _expected_households(row["census_households"], row["household_status"], row["area_fraction"])
        for row in prepared
    ]
    allocated = allocate_expected(expected)
    buildings_by_group = _buildings_by_group(buildings, study, analysis_crs, minimum_building_area_m2)
    slots: list[dict[str, object]] = []
    unplaced = 0
    for row, count, expected_value in zip(prepared, allocated, expected, strict=True):
        if count == 0:
            continue
        sizes, size_status = margin_labels(row, SIZE_PARTS, count)
        vehicles, vehicle_status = margin_labels(row, VEHICLE_PARTS, count)
        band, basis, income_status = income_band(row["median_income"], row["income_status"], income_breaks)
        footprints = buildings_by_group.get(row["block_group_geoid"], [])
        placed = _placement_slots(
            footprints,
            row["intersection"],
            count,
            minimum_building_area_m2,
        )
        unplaced += count - len(placed)
        for index, placement in enumerate(placed):
            size_label = sizes[index] if size_status == "reported" else ""
            vehicle_label = vehicles[index] if vehicle_status == "reported" else ""
            slots.append(
                {
                    "block_group": row["block_group_geoid"],
                    "polygon": placement["polygon"],
                    "placement_method": placement["method"],
                    "building_osm_id": placement["osmid"],
                    "household_size_label": size_label,
                    "household_size": household_size_value(size_label),
                    "household_size_status": size_status,
                    "vehicle_availability": vehicle_label,
                    "vehicle_status": vehicle_status,
                    "income_band": band,
                    "income_basis": basis,
                    "income_status": income_status,
                    "area_fraction": round(float(row["area_fraction"]), 8),
                    "census_households": _whole_or_blank(row["census_households"], row["household_status"]),
                    "area_weighted_expected_households": round(float(expected_value), 4),
                    "synthetic_households_in_block_group": len(placed),
                }
            )
    if not slots and sum(allocated) > 0 and unplaced == sum(allocated):
        raise ProjectError("no household could be placed inside the study area")
    points, methods = _sample_points(
        [slot["polygon"] for slot in slots],
        random_seed,
        seed_offset,
        placement_attempts,
    )
    study_projected = _project_study(study, analysis_crs)
    prepared_cover = prep(study_projected.buffer(0.05))
    outside = [index for index, point in enumerate(points) if not prepared_cover.covers(point)]
    if outside:
        raise ProjectError(f"{len(outside)} household points fell outside the study area")
    transformed = gpd.GeoSeries(points, crs=analysis_crs).to_crs(STORAGE_CRS)
    rows = []
    for index, slot in enumerate(slots):
        point = transformed.iloc[index]
        rows.append(
            {
                "household_id": f"hh-{index + 1:06d}",
                "latitude": round(float(point.y), 8),
                "longitude": round(float(point.x), 8),
                "block_group": slot["block_group"],
                "household_size": slot["household_size"],
                "household_size_label": slot["household_size_label"],
                "household_size_status": slot["household_size_status"],
                "income_band": slot["income_band"],
                "income_basis": slot["income_basis"],
                "income_status": slot["income_status"],
                "vehicle_availability": slot["vehicle_availability"],
                "vehicle_status": slot["vehicle_status"],
                "demand_weight": 1.0,
                "demand_weight_rule": demand_weight_rule,
                "placement_method": slot["placement_method"],
                "point_sample": methods[index],
                "building_osm_id": slot["building_osm_id"],
                "area_fraction": slot["area_fraction"],
                "census_households": slot["census_households"],
                "area_weighted_expected_households": slot["area_weighted_expected_households"],
                "synthetic_households_in_block_group": slot["synthetic_households_in_block_group"],
                "random_seed": random_seed,
                "data_class": "synthetic",
                "storage_crs": STORAGE_CRS,
                "inside_study_area": True,
            }
        )
    frame = pd.DataFrame(rows, columns=list(HOUSEHOLD_COLUMNS))
    frame.attrs["unplaced_households"] = unplaced
    frame.attrs["allocated_households"] = int(sum(allocated))
    frame.attrs["area_weighted_expected"] = float(sum(expected))
    return frame


def read_households(path) -> pd.DataFrame:
    """Read the synthetic household table and reject an unlabeled file."""
    file_path = path
    if not file_path.is_file():
        raise ProjectError(f"Synthetic households were not found: {file_path}")
    frame = pd.read_csv(
        file_path,
        dtype={"household_id": str, "block_group": str, "building_osm_id": str, "data_class": str},
    )
    missing = [column for column in REQUIRED_HOUSEHOLD_COLUMNS if column not in frame.columns]
    if missing:
        raise ProjectError(f"Synthetic households are missing columns: {missing}")
    if frame.empty:
        raise ProjectError("Synthetic household file has no rows")
    if not frame["data_class"].eq("synthetic").all():
        raise ProjectError("Household rows must be labeled synthetic")
    return frame


def _prepare_block_groups(block_groups: gpd.GeoDataFrame, study: BaseGeometry, analysis_crs: str) -> list[dict]:
    """Keep the census cells used for counts and attributes, plus the clipped polygon.

    The full ACS table is wider than a named tuple, so this returns plain dicts.
    """
    projected = block_groups.to_crs(analysis_crs).copy()
    projected["geometry"] = projected.geometry.make_valid()
    study_projected = _project_study(study, analysis_crs)
    needed = _census_columns()
    missing = [column for column in needed if column not in projected.columns]
    if missing:
        raise ProjectError(f"block groups are missing census columns: {missing[:6]}")
    records = []
    for _, row in projected.iterrows():
        geometry = make_valid(row.geometry)
        intersection = _polygonal(make_valid(geometry.intersection(study_projected)))
        area = float(geometry.area)
        fraction = 0.0 if area <= 0 else float(intersection.area) / area
        record = {column: row[column] for column in needed}
        record["block_group_geoid"] = _identifier(row["block_group_geoid"])
        record["intersection"] = intersection
        record["area_fraction"] = fraction
        record["census_households"] = _lookup_number(row, "B11001_E001_parsed")
        record["household_status"] = _text(row.get("B11001_E001_status"))
        record["median_income"] = _lookup_number(row, "B19013_E001_parsed")
        record["income_status"] = _text(row.get("B19013_E001_status"))
        records.append(record)
    records.sort(key=lambda item: item["block_group_geoid"])
    return records


def _census_columns() -> list[str]:
    columns = [
        "block_group_geoid",
        "B11001_E001_parsed",
        "B11001_E001_status",
        "B19013_E001_parsed",
        "B19013_E001_status",
    ]
    for parts in (SIZE_PARTS, VEHICLE_PARTS):
        for _label, cells in parts:
            for cell in cells:
                columns.append(f"{cell}_parsed")
                columns.append(f"{cell}_status")
    return columns


def _buildings_by_group(buildings, study, analysis_crs: str, minimum_area: float) -> dict[str, list[dict]]:
    if buildings.empty:
        return {}
    projected = buildings.to_crs(analysis_crs).copy()
    projected["geometry"] = projected.geometry.make_valid()
    study_projected = _project_study(study, analysis_crs)
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row_id, row in projected.reset_index(drop=True).iterrows():
        geoid = _identifier(row.get("block_group_geoid"))
        if geoid == "":
            continue
        clip = _polygonal(make_valid(row.geometry.intersection(study_projected)))
        if clip.is_empty or float(clip.area) < minimum_area:
            continue
        grouped[geoid].append(
            {
                "row_id": int(row_id),
                "osmid": _identifier(row.get("osmid")),
                "polygon": clip,
                "area": float(clip.area),
            }
        )
    for geoid in grouped:
        grouped[geoid].sort(key=lambda item: (item["osmid"], item["row_id"]))
    return grouped


def _placement_slots(footprints: list[dict], intersection: BaseGeometry, count: int, minimum_area: float) -> list[dict]:
    if footprints:
        counts = largest_remainder([item["area"] for item in footprints], count)
        slots = []
        for footprint, footprint_count in zip(footprints, counts, strict=True):
            slots.extend(
                {
                    "polygon": footprint["polygon"],
                    "method": "residential_building",
                    "osmid": footprint["osmid"],
                }
                for _repeat in range(footprint_count)
            )
        return slots
    polygon = _polygonal(intersection)
    if polygon.is_empty or float(polygon.area) < minimum_area:
        return []
    return [
        {
            "polygon": polygon,
            "method": "study_intersection_without_residential_building",
            "osmid": "",
        }
        for _repeat in range(count)
    ]


def _sample_points(polygons: list, seed: int, offset: int, attempts: int) -> tuple[list[Point], list[str]]:
    generator = seeded_generator(seed, offset)
    points: list[Point] = []
    methods: list[str] = []
    for polygon in polygons:
        point, method = _sample_one(polygon, generator, attempts)
        points.append(point)
        methods.append(method)
    return points, methods


def _sample_one(polygon: BaseGeometry, generator: np.random.Generator, attempts: int) -> tuple[Point, str]:
    min_x, min_y, max_x, max_y = polygon.bounds
    if max_x > min_x and max_y > min_y:
        for _attempt in range(attempts):
            point = Point(float(generator.uniform(min_x, max_x)), float(generator.uniform(min_y, max_y)))
            if polygon.covers(point):
                return point, "random_interior"
    return polygon.representative_point(), "representative_point"


def _project_study(study: BaseGeometry, analysis_crs: str) -> BaseGeometry:
    projected = gpd.GeoSeries([study], crs=STORAGE_CRS).to_crs(analysis_crs).iloc[0]
    return make_valid(projected)


def _polygonal(geometry: BaseGeometry) -> BaseGeometry:
    geometry = make_valid(geometry)
    if geometry.is_empty:
        return geometry
    if geometry.geom_type in {"Polygon", "MultiPolygon"}:
        return geometry
    parts = [
        part
        for part in getattr(geometry, "geoms", [])
        if part.geom_type in {"Polygon", "MultiPolygon"} and not part.is_empty
    ]
    if not parts:
        return Point().buffer(0)
    return max(parts, key=lambda part: part.area)


def _expected_households(census_households: float | None, status: str, fraction: float) -> float:
    if status != "reported" or census_households is None or (isinstance(census_households, float) and math.isnan(census_households)):
        return 0.0
    if census_households < 0 or fraction <= 0:
        return 0.0
    return float(census_households) * float(fraction)


def _lookup_number(mapping: dict, column: str) -> float | None:
    value = mapping.get(column)
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(number):
        return None
    return number


def _whole_or_blank(value: float | None, status: str) -> int | str:
    if status != "reported" or value is None or (isinstance(value, float) and math.isnan(value)):
        return ""
    if float(value).is_integer():
        return int(value)
    return ""


def _identifier(value: object) -> str:
    if value is None:
        return ""
    try:
        if isinstance(value, float) and math.isnan(value):
            return ""
    except TypeError:
        return ""
    text = str(value).strip()
    if text.endswith(".0"):
        text = text[:-2]
    if text.lower() in {"", "nan", "none"}:
        return ""
    return text


def _text(value: object) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if text.lower() in {"nan", "none"}:
        return ""
    return text
