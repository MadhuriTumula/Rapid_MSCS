"""Run Phase 2: driving network, block groups, and residential buildings.

Execute from the repository root:

    .venv/bin/python -m data_collection.phase2
    .venv/bin/python -m data_collection.phase2 --refresh
"""

import csv
import json
import sys
from pathlib import Path

import geopandas as gpd
import networkx as nx
import osmnx as ox
import pandas as pd
from shapely.geometry import Point, shape

from data_collection.downloads import download_file, filter_delimited_download
from preprocessing.buildings import classification_reason, is_residential, usable_footprint
from preprocessing.census_values import block_group_geoid, parse_census_value
from preprocessing.network import edge_speed_and_time
from utils.config import load_project
from utils.exceptions import ProjectError
from utils.logging import configure_logging
from visualization.geography_maps import write_demographic_map, write_road_map

STORAGE_CRS = "EPSG:4326"


def run_phase2(project_root: Path | None = None, *, refresh: bool = False) -> dict[str, object]:
    """Download and write the Phase 2 geographic outputs."""
    config = load_project(project_root)
    logger = configure_logging(config.project_root)
    geography = config.geography
    outputs = geography.resolved_outputs(config.project_root)
    study_path = config.study_area.boundary_path
    if study_path is None or not study_path.is_file():
        raise ProjectError("Phase 2 requires the Phase 1 study-area GeoJSON")
    study = _read_study_geometry(study_path)
    user_agent = config.study_area.store_collection.user_agent
    analysis_crs = config.study_area.analysis_crs

    network_summary = _build_network(
        study, geography, outputs, user_agent, analysis_crs, logger, refresh=refresh
    )
    census_summary = _build_census(
        study, geography, outputs, user_agent, analysis_crs, logger, refresh=refresh
    )
    building_summary = _build_buildings(
        study, geography, outputs, user_agent, analysis_crs, logger, refresh=refresh
    )
    summary = {**network_summary, **census_summary, **building_summary}
    logger.info("Phase 2 summary: %s", summary)
    return summary


def _read_study_geometry(path: Path):
    document = json.loads(path.read_text(encoding="utf-8"))
    features = document.get("features") or []
    if not features:
        raise ProjectError(f"Study area file has no features: {path}")
    geometry = shape(features[0]["geometry"])
    if geometry.is_empty:
        raise ProjectError("Study area geometry is empty")
    return geometry


def _build_network(study, geography, outputs, user_agent, analysis_crs, logger, *, refresh: bool):
    del user_agent
    graph_path = outputs["road_network"]
    buffered = _buffer_study_area(study, geography.buffer_meters, analysis_crs)
    if graph_path.is_file() and not refresh:
        graph = ox.load_graphml(graph_path)
    else:
        logger.info("Downloading the driving network with OSMnx")
        graph = ox.graph_from_polygon(buffered, network_type=geography.network_type, simplify=True)
        _annotate_edges(graph, geography.fallback_speed_kph)
        graph_path.parent.mkdir(parents=True, exist_ok=True)
        ox.save_graphml(graph, graph_path)
    components = list(nx.weakly_connected_components(graph))
    largest = max(components, key=len) if components else set()
    largest_share = (len(largest) / graph.number_of_nodes()) if graph.number_of_nodes() else 0.0
    _write_nodes(graph, largest, outputs["road_nodes"])
    _write_edges(graph, outputs["road_edges"])
    snap_summary = _snap_stores(
        graph,
        largest,
        outputs["store_snap"],
        geography.max_snap_meters,
        analysis_crs,
        _stores_path(outputs),
    )
    summary_row = {
        "nodes": graph.number_of_nodes(),
        "edges": graph.number_of_edges(),
        "weak_components": len(components),
        "largest_component_nodes": len(largest),
        "largest_component_share": f"{largest_share:.6f}",
        "buffer_meters": geography.buffer_meters,
        "analysis_crs": analysis_crs,
        "storage_crs": STORAGE_CRS,
        "travel_time_basis": "edge_length_and_speed_estimate",
        **snap_summary,
    }
    _write_dict_row(outputs["network_summary"], summary_row)
    write_road_map(graph, study, outputs["store_snap"], outputs["road_map"])
    logger.info(
        "Network has %s nodes, %s weak components, largest share %.3f",
        summary_row["nodes"],
        summary_row["weak_components"],
        largest_share,
    )
    return summary_row


def _stores_path(outputs: dict[str, Path]) -> Path:
    """Selected stores are the Phase 1 cleaned file beside the processed tree."""
    return outputs["road_network"].parents[1] / "stores" / "stores_cleaned.geojson"


def _buffer_study_area(study, buffer_meters: float, analysis_crs: str):
    frame = gpd.GeoDataFrame(geometry=[study], crs=STORAGE_CRS).to_crs(analysis_crs)
    buffered = frame.buffer(buffer_meters).to_crs(STORAGE_CRS).iloc[0]
    if not buffered.is_valid:
        buffered = buffered.buffer(0)
    return buffered


def _annotate_edges(graph, speeds: dict[str, float]) -> None:
    for _u, _v, _key, data in graph.edges(keys=True, data=True):
        speed, source, seconds = edge_speed_and_time(
            data.get("length"), data.get("maxspeed"), data.get("highway"), speeds
        )
        data["speed_kph"] = speed
        data["speed_source"] = source
        data["travel_time_seconds"] = seconds


def _write_nodes(graph, largest: set, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=(
                "node_id",
                "longitude",
                "latitude",
                "street_count",
                "in_largest_component",
                "storage_crs",
            ),
        )
        writer.writeheader()
        for node_id, data in graph.nodes(data=True):
            writer.writerow(
                {
                    "node_id": node_id,
                    "longitude": data.get("x"),
                    "latitude": data.get("y"),
                    "street_count": data.get("street_count", ""),
                    "in_largest_component": node_id in largest,
                    "storage_crs": STORAGE_CRS,
                }
            )


def _write_edges(graph, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    fields = (
        "u",
        "v",
        "key",
        "osmid",
        "highway",
        "name",
        "oneway",
        "length_m",
        "speed_kph",
        "speed_source",
        "travel_time_seconds",
        "storage_crs",
        "travel_time_basis",
    )
    with destination.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for u_node, v_node, key, data in graph.edges(keys=True, data=True):
            writer.writerow(
                {
                    "u": u_node,
                    "v": v_node,
                    "key": key,
                    "osmid": _cell(data.get("osmid")),
                    "highway": _cell(data.get("highway")),
                    "name": _cell(data.get("name")),
                    "oneway": data.get("oneway", ""),
                    "length_m": data.get("length", ""),
                    "speed_kph": "" if data.get("speed_kph") is None else data.get("speed_kph"),
                    "speed_source": data.get("speed_source", ""),
                    "travel_time_seconds": (
                        "" if data.get("travel_time_seconds") is None else data.get("travel_time_seconds")
                    ),
                    "storage_crs": STORAGE_CRS,
                    "travel_time_basis": "edge_length_and_speed_estimate",
                }
            )


def _snap_stores(graph, largest, destination, max_snap_meters, analysis_crs, stores_path: Path):
    if not stores_path.is_file():
        raise ProjectError(f"Selected stores were not found: {stores_path}")
    stores = json.loads(stores_path.read_text(encoding="utf-8"))
    node_ids = []
    longitudes = []
    latitudes = []
    for node_id, data in graph.nodes(data=True):
        if node_id not in largest:
            continue
        if "x" not in data or "y" not in data:
            continue
        node_ids.append(node_id)
        longitudes.append(float(data["x"]))
        latitudes.append(float(data["y"]))
    if not node_ids:
        raise ProjectError("The largest network component has no coordinates")
    nodes = gpd.GeoSeries(
        [Point(lon, lat) for lon, lat in zip(longitudes, latitudes)], crs=STORAGE_CRS
    ).to_crs(analysis_crs)
    node_x = nodes.x.to_numpy()
    node_y = nodes.y.to_numpy()
    rows = []
    snapped = 0
    for feature in stores.get("features", []):
        properties = feature.get("properties") or {}
        geometry = shape(feature["geometry"])
        point = geometry if geometry.geom_type == "Point" else geometry.representative_point()
        projected = gpd.GeoSeries([point], crs=STORAGE_CRS).to_crs(analysis_crs).iloc[0]
        distance_x = node_x - projected.x
        distance_y = node_y - projected.y
        index = int((distance_x * distance_x + distance_y * distance_y).argmin())
        distance_m = float((distance_x[index] ** 2 + distance_y[index] ** 2) ** 0.5)
        accepted = distance_m <= max_snap_meters
        if accepted:
            snapped += 1
        rows.append(
            {
                "store_id": properties.get("store_id", ""),
                "name": properties.get("name", ""),
                "node_id": node_ids[index] if accepted else "",
                "snap_distance_m": f"{distance_m:.2f}",
                "snapped": accepted,
                "max_snap_meters": max_snap_meters,
                "analysis_crs": analysis_crs,
                "storage_crs": STORAGE_CRS,
            }
        )
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]) if rows else ["store_id"])
        writer.writeheader()
        writer.writerows(rows)
    return {"stores_snapped": snapped, "stores_unsnapped": len(rows) - snapped}


def _build_census(study, geography, outputs, user_agent, analysis_crs, logger, *, refresh: bool):
    raw_dir = outputs["raw_acs_dir"]
    raw_dir.mkdir(parents=True, exist_ok=True)
    frames = []
    for table in geography.tables:
        destination = raw_dir / f"{table.id.lower()}_fulton.dat"
        path, kept = filter_delimited_download(
            table.url,
            destination,
            user_agent,
            refresh=refresh,
            prefix=geography.block_group_prefix,
        )
        logger.info("ACS %s kept %s Fulton block-group rows", table.id, kept)
        frame = pd.read_csv(path, sep="|", dtype=str)
        frame["block_group_geoid"] = frame["GEO_ID"].map(
            lambda value: block_group_geoid(str(value), geography.block_group_prefix)
        )
        frames.append(frame.drop(columns=["GEO_ID"]))
    acs = frames[0]
    for extra in frames[1:]:
        acs = acs.merge(extra, on="block_group_geoid", how="outer")
    tiger_path = download_file(geography.tiger_url, outputs["raw_tiger"], user_agent, refresh=refresh)
    tiger = gpd.read_file(tiger_path)
    if tiger.crs is None:
        raise ProjectError("TIGER block groups have no CRS")
    source_crs = tiger.crs.to_string()
    tiger = tiger.to_crs(STORAGE_CRS)
    geoid_column = "GEOID" if "GEOID" in tiger.columns else "GEOID20"
    if geoid_column not in tiger.columns:
        raise ProjectError("TIGER block groups have no GEOID column")
    tiger["block_group_geoid"] = tiger[geoid_column].astype(str)
    county = tiger[
        (tiger["STATEFP"].astype(str) == geography.state_fips)
        & (tiger["COUNTYFP"].astype(str) == geography.county_fips)
    ].copy()
    study_frame = gpd.GeoDataFrame(geometry=[study], crs=STORAGE_CRS)
    intersecting = county[county.geometry.intersects(study_frame.geometry.iloc[0])].copy()
    joined = intersecting.merge(acs, on="block_group_geoid", how="left", indicator=True)
    missing_acs = int((joined["_merge"] != "both").sum())
    acs_ids = set(acs["block_group_geoid"].dropna())
    geometry_ids = set(county["block_group_geoid"])
    unmatched = sorted(acs_ids - geometry_ids)
    unmatched_frame = acs[acs["block_group_geoid"].isin(unmatched)].copy()
    unmatched_frame.to_csv(outputs["acs_unmatched"], index=False)
    value_columns = [
        column
        for column in joined.columns
        if column not in {"geometry", "block_group_geoid", "_merge"}
        and column.startswith("B")
    ]
    for column in value_columns:
        parsed = joined[column].map(parse_census_value)
        joined[f"{column}_parsed"] = [item.parsed for item in parsed]
        joined[f"{column}_status"] = [item.status for item in parsed]
    joined["acs_join_status"] = joined["_merge"].map(
        lambda value: "matched" if value == "both" else "missing_acs_row"
    )
    joined["storage_crs"] = STORAGE_CRS
    joined["source_crs"] = source_crs
    joined["analysis_crs"] = analysis_crs
    joined["acs_year"] = geography.census_year
    joined["tiger_year"] = geography.tiger_year
    joined["data_class"] = "public_source"
    joined = joined.drop(columns=["_merge"])
    area = joined.to_crs(analysis_crs).geometry.area
    joined["land_area_square_meters_analysis_crs"] = area
    outputs["block_groups"].parent.mkdir(parents=True, exist_ok=True)
    joined.to_file(outputs["block_groups"], driver="GeoJSON")
    table = pd.DataFrame(joined.drop(columns="geometry"))
    table.to_csv(outputs["acs_demographics"], index=False)
    write_demographic_map(joined, study, outputs["demographic_map"])
    logger.info(
        "Study-area block groups: %s, missing ACS rows: %s, ACS rows without TIGER geometry: %s",
        len(joined),
        missing_acs,
        len(unmatched_frame),
    )
    return {
        "block_groups": len(joined),
        "block_groups_missing_acs": missing_acs,
        "acs_rows_without_geometry": len(unmatched_frame),
        "tiger_source_crs": source_crs,
    }


def _build_buildings(study, geography, outputs, user_agent, analysis_crs, logger, *, refresh: bool):
    del user_agent
    raw_path = outputs["raw_buildings"]
    if raw_path.is_file() and not refresh:
        buildings = gpd.read_file(raw_path)
    else:
        logger.info("Downloading OSM building footprints")
        buildings = ox.features_from_polygon(study, tags={"building": True})
        buildings = buildings.reset_index()
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        _json_safe(buildings).to_file(raw_path, driver="GeoJSON")
    if buildings.crs is None:
        buildings = buildings.set_crs(STORAGE_CRS)
    else:
        buildings = buildings.to_crs(STORAGE_CRS)
    block_groups = gpd.read_file(outputs["block_groups"])
    residential_rows = []
    counts = {
        "input_features": len(buildings),
        "residential": 0,
        "not_residential": 0,
        "not_a_polygon": 0,
        "invalid_geometry": 0,
    }
    for _index, row in buildings.iterrows():
        tags = row.to_dict()
        reason = classification_reason(
            tags, geography.residential_values, geography.residential_use_values
        )
        footprint = usable_footprint(row.geometry)
        if footprint is None:
            counts["not_a_polygon" if row.geometry.geom_type not in {"Polygon", "MultiPolygon"} else "invalid_geometry"] += 1
            continue
        if not is_residential(tags, geography.residential_values, geography.residential_use_values):
            counts["not_residential"] += 1
            continue
        residential_rows.append(
            {
                "osmid": _cell(tags.get("osmid", tags.get("id", ""))),
                "building": _cell(tags.get("building")),
                "building_use": _cell(tags.get("building:use")),
                "classification_reason": reason,
                "storage_crs": STORAGE_CRS,
                "analysis_crs": analysis_crs,
                "data_class": "derived",
                "geometry": footprint,
            }
        )
        counts["residential"] += 1
    if residential_rows:
        residential = gpd.GeoDataFrame(residential_rows, geometry="geometry", crs=STORAGE_CRS)
        points = residential.copy()
        points["geometry"] = points.representative_point()
        assigned = points.sjoin(
            block_groups[["block_group_geoid", "geometry"]],
            how="left",
            predicate="within",
        )
        assigned = assigned[~assigned.index.duplicated(keep="first")]
        residential["block_group_geoid"] = assigned["block_group_geoid"].fillna("").astype(str)
        residential["block_group_assignment"] = residential["block_group_geoid"].map(
            lambda value: "representative_point" if value else "unassigned"
        )
        residential["area_square_meters"] = residential.to_crs(analysis_crs).geometry.area
    else:
        residential = gpd.GeoDataFrame(
            {
                "osmid": [],
                "building": [],
                "area_square_meters": [],
                "block_group_geoid": [],
                "storage_crs": [],
                "analysis_crs": [],
                "data_class": [],
            },
            geometry=[],
            crs=STORAGE_CRS,
        )
    outputs["residential_buildings"].parent.mkdir(parents=True, exist_ok=True)
    residential.to_file(outputs["residential_buildings"], driver="GeoJSON")
    _write_dict_row(outputs["building_summary"], counts)
    logger.info("Building classification: %s", counts)
    return counts


def _write_dict_row(destination: Path, row: dict) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(row))
        writer.writeheader()
        writer.writerow(row)


def _json_safe(frame: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Turn list-valued OSM tags into text so GeoJSON can store them."""
    safe = frame.copy()
    for column in safe.columns:
        if column == "geometry":
            continue
        if safe[column].map(lambda value: isinstance(value, (list, tuple, dict))).any():
            safe[column] = safe[column].map(_cell)
    return safe


def _cell(value: object) -> str:
    if isinstance(value, (list, tuple)):
        return ";".join(str(item) for item in value)
    if value is None:
        return ""
    return str(value)


def main(argv: list[str] | None = None) -> None:
    arguments = list(sys.argv[1:] if argv is None else argv)
    refresh = "--refresh" in arguments
    unknown = [item for item in arguments if item != "--refresh"]
    if unknown:
        raise SystemExit(f"Unknown arguments: {unknown}")
    summary = run_phase2(refresh=refresh)
    print(
        "Phase 2 network: "
        f"{summary['nodes']} nodes, {summary['weak_components']} weak components, "
        f"{summary['stores_snapped']} stores snapped."
    )
    print(
        "Block groups intersecting the study area: "
        f"{summary['block_groups']} ({summary['block_groups_missing_acs']} missing ACS)."
    )
    print(f"Residential buildings: {summary['residential']}.")


if __name__ == "__main__":
    main()
