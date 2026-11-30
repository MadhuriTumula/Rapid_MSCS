"""Run Phase 1: official study boundary and supermarket candidates.

Execute from the repository root:

    .venv/bin/python -m data_collection.phase1
    .venv/bin/python -m data_collection.phase1 --refresh
"""

import csv
import sys
from pathlib import Path

from data_collection.boundaries import (
    build_study_geometry,
    download_neighborhoods,
    measure_study_area,
    write_study_area,
)
from data_collection.overpass import download_overpass, overpass_query, parse_store_elements
from preprocessing.stores import StoreDecision, _store_id, classify_stores
from utils.config import load_project
from utils.logging import configure_logging
from visualization.store_map import write_store_geojson, write_store_map

REPORT_FIELDS = (
    "store_id",
    "osm_type",
    "osm_id",
    "name",
    "brand",
    "operator",
    "address",
    "latitude",
    "longitude",
    "geometry_type",
    "verification_status",
    "inclusion",
    "duplicate_of",
    "distance_to_match_m",
    "review_note",
    "data_class",
)


def run_phase1(project_root: Path | None = None, *, refresh: bool = False) -> dict[str, object]:
    """Download, dissolve, classify, and write the Phase 1 outputs."""
    config = load_project(project_root)
    logger = configure_logging(config.project_root)
    study = config.study_area
    outputs = study.outputs.resolved(config.project_root)
    boundary_source = config.data_sources.dataset(study.selection.source_dataset_id)
    if boundary_source.source_url is None:
        raise RuntimeError("The neighborhood dataset has no source URL")

    raw_neighborhoods = download_neighborhoods(
        boundary_source.source_url,
        study.selection.name_field,
        study.selection.selected_names,
        study.store_collection.user_agent,
        outputs["raw_neighborhoods"],
        refresh=refresh,
    )
    geometry, source_properties = build_study_geometry(
        raw_neighborhoods,
        study.selection.name_field,
        study.selection.selected_names,
    )
    measurement = measure_study_area(geometry, study.analysis_crs)
    logger.info(
        "Study area %.3f km^2 at centroid %.5f, %.5f in %s",
        measurement["area_square_kilometers"],
        measurement["centroid_longitude"],
        measurement["centroid_latitude"],
        measurement["analysis_crs"],
    )
    fips_values = sorted(
        {
            str(item["FULLFIPS"])
            for item in source_properties
            if item.get("FULLFIPS") not in (None, "")
        }
    )
    npus = sorted(
        {str(item["NPU"]) for item in source_properties if item.get("NPU") not in (None, "")}
    )
    write_study_area(
        geometry,
        outputs["study_area"],
        {
            "study_area_id": study.id,
            "label": study.label,
            "data_class": "derived",
            "source_dataset_id": study.selection.source_dataset_id,
            "constituent_names": list(study.selection.selected_names),
            "constituent_npus": npus,
            "source_full_fips": fips_values,
            "source_full_fips_status": (
                "provided" if fips_values else "not_provided_by_source"
            ),
            "storage_crs": study.storage_crs,
            "analysis_crs": measurement["analysis_crs"],
            "analysis_crs_spans_multiple_utm_zones": measurement["spans_multiple_utm_zones"],
            "centroid_longitude": measurement["centroid_longitude"],
            "centroid_latitude": measurement["centroid_latitude"],
            "area_square_kilometers": measurement["area_square_kilometers"],
            "date_accessed": boundary_source.date_accessed,
        },
    )

    query = overpass_query(
        geometry.bounds,
        study.store_collection.osm_key,
        study.store_collection.osm_value,
    )
    raw_overpass = download_overpass(
        study.store_collection.overpass_url,
        query,
        study.store_collection.user_agent,
        outputs["raw_overpass"],
        refresh=refresh,
    )
    features = parse_store_elements(raw_overpass)
    decisions = classify_stores(
        features,
        geometry,
        study.analysis_crs,
        study.store_collection.duplicate_distance_meters,
        study.store_collection.confirmed_stores,
        study.store_collection.excluded_stores,
        study.store_collection.unresolved_checks,
    )
    selected = [item for item in decisions if item.inclusion == "selected"]
    logger.info(
        "Classified %s OSM candidates; %s selected and %s excluded",
        len(decisions),
        len(selected),
        len(decisions) - len(selected),
    )
    collection_note = {
        "data_class": "derived",
        "study_area_id": study.id,
        "osm_tag": f"{study.store_collection.osm_key}={study.store_collection.osm_value}",
        "source": "OpenStreetMap via Overpass",
    }
    write_store_geojson(
        decisions,
        outputs["stores_raw"],
        include_excluded=True,
        collection_properties={**collection_note, "contents": "all candidates with coordinates"},
    )
    write_store_geojson(
        decisions,
        outputs["stores_cleaned"],
        include_excluded=False,
        collection_properties={**collection_note, "contents": "selected stores"},
    )
    _write_report(decisions, outputs["validation_report"], selected_only=False)
    _write_report(decisions, outputs["stores_csv"], selected_only=True)
    write_store_map(geometry, decisions, outputs["store_map"], study.label)
    summary = {
        "candidates": len(decisions),
        "selected": len(selected),
        "confirmed": sum(item.verification_status == "confirmed" for item in selected),
        "potential": sum(item.verification_status == "potential" for item in selected),
        "area_square_kilometers": measurement["area_square_kilometers"],
        "analysis_crs": measurement["analysis_crs"],
        "outputs": {name: str(path) for name, path in outputs.items()},
    }
    logger.info("Phase 1 summary: %s", summary)
    return summary


def _write_report(decisions: list[StoreDecision], destination: Path, *, selected_only: bool) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    rows = decisions if not selected_only else [item for item in decisions if item.inclusion == "selected"]
    with destination.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=REPORT_FIELDS)
        writer.writeheader()
        for decision in rows:
            feature = decision.feature
            writer.writerow(
                {
                    "store_id": _store_id(feature),
                    "osm_type": feature.osm_type,
                    "osm_id": feature.osm_id,
                    "name": feature.name or "",
                    "brand": feature.brand or "",
                    "operator": feature.operator or "",
                    "address": feature.address or "",
                    "latitude": "" if decision.latitude is None else f"{decision.latitude:.7f}",
                    "longitude": "" if decision.longitude is None else f"{decision.longitude:.7f}",
                    "geometry_type": feature.geometry.geom_type,
                    "verification_status": decision.verification_status,
                    "inclusion": decision.inclusion,
                    "duplicate_of": decision.duplicate_of or "",
                    "distance_to_match_m": (
                        ""
                        if decision.distance_to_match_m is None
                        else f"{decision.distance_to_match_m:.1f}"
                    ),
                    "review_note": decision.review_note,
                    "data_class": "derived" if selected_only else "public_source",
                }
            )


def main(argv: list[str] | None = None) -> None:
    arguments = list(sys.argv[1:] if argv is None else argv)
    refresh = "--refresh" in arguments
    unknown = [item for item in arguments if item != "--refresh"]
    if unknown:
        raise SystemExit(f"Unknown arguments: {unknown}")
    summary = run_phase1(refresh=refresh)
    print(
        "Phase 1 wrote "
        f"{summary['selected']} selected stores "
        f"({summary['confirmed']} confirmed, {summary['potential']} potential) "
        f"from {summary['candidates']} candidates."
    )
    print(f"Study area: {summary['area_square_kilometers']:.3f} km^2, {summary['analysis_crs']}")


if __name__ == "__main__":
    main()
