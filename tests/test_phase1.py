"""Phase 1 geometry, CRS, and store-classification tests.

These tests use small geometries. They do not call Overpass or the City service.
"""

import pytest
from pyproj import Transformer
from shapely.geometry import Point, box

from data_collection.boundaries import build_study_geometry
from data_collection.overpass import overpass_query, parse_store_elements
from gis.crs import crs_report, utm_epsg
from preprocessing.stores import StoreFeature, classify_stores, format_address


def _feature(
    osm_id: str,
    geometry,
    *,
    name: str | None = "Publix",
    brand: str | None = "Publix",
    address: str | None = "1 Peachtree Road",
    osm_type: str = "node",
) -> StoreFeature:
    return StoreFeature(
        osm_type=osm_type,
        osm_id=osm_id,
        name=name,
        brand=brand,
        operator=None,
        address=address,
        geometry=geometry,
    )


def _offset(longitude: float, latitude: float, east_meters: float, north_meters: float) -> Point:
    forward = Transformer.from_crs("EPSG:4326", "EPSG:32616", always_xy=True)
    backward = Transformer.from_crs("EPSG:32616", "EPSG:4326", always_xy=True)
    easting, northing = forward.transform(longitude, latitude)
    moved_lon, moved_lat = backward.transform(easting + east_meters, northing + north_meters)
    return Point(moved_lon, moved_lat)


def test_utm_zone_for_buckhead_centroid() -> None:
    assert utm_epsg(-84.37, 33.85) == "EPSG:32616"
    assert utm_epsg(-83.5, 33.85) == "EPSG:32617"


def test_crs_report_rejects_the_other_zone() -> None:
    geometry = box(-84.38, 33.84, -84.36, 33.86)
    report = crs_report(geometry, "EPSG:32616")
    assert report["spans_multiple_utm_zones"] is False
    with pytest.raises(ValueError, match="EPSG:32617"):
        crs_report(geometry, "EPSG:32617")


def test_address_keeps_missing_parts_missing() -> None:
    assert format_address({"addr:street": "Roswell Road Northeast"}) == "Roswell Road Northeast"
    assert format_address({}) is None
    assert "Atlanta" not in (format_address({"addr:housenumber": "3750", "addr:street": "Roswell Road"}) or "")


def test_overpass_query_uses_the_configured_tag_and_bbox() -> None:
    query = overpass_query((-84.4, 33.8, -84.3, 33.9), "shop", "supermarket")
    assert 'node["shop"="supermarket"]' in query
    assert "33.8,-84.4,33.9,-84.3" in query


def test_parser_does_not_copy_name_into_brand() -> None:
    features = parse_store_elements(
        {
            "elements": [
                {
                    "type": "node",
                    "id": 10,
                    "lon": -84.37,
                    "lat": 33.85,
                    "tags": {"shop": "supermarket", "name": "Neighborhood Market"},
                }
            ]
        }
    )
    assert features[0].name == "Neighborhood Market"
    assert features[0].brand is None


def test_polygon_store_uses_an_interior_representative_point() -> None:
    polygon = box(-84.372, 33.848, -84.370, 33.850)
    study = box(-84.39, 33.83, -84.35, 33.87)
    decisions = classify_stores(
        [_feature("7", polygon, osm_type="way")],
        study,
        "EPSG:32616",
        75,
        (),
    )
    decision = decisions[0]
    assert decision.inclusion == "selected"
    assert polygon.covers(Point(decision.longitude, decision.latitude))


def test_same_name_within_75_meters_is_a_duplicate() -> None:
    study = box(-84.40, 33.82, -84.34, 33.88)
    origin = Point(-84.37, 33.85)
    nearby = _offset(-84.37, 33.85, 40, 0)
    decisions = classify_stores(
        [
            _feature("1", origin, osm_type="node"),
            _feature("2", nearby, osm_type="way", address=None),
        ],
        study,
        "EPSG:32616",
        75,
        (),
    )
    by_id = {item.feature.osm_id: item for item in decisions}
    assert by_id["1"].inclusion == "selected"
    assert by_id["2"].verification_status == "excluded_duplicate"
    assert by_id["2"].duplicate_of == "osm-node-1"


def test_different_names_within_75_meters_are_both_retained() -> None:
    study = box(-84.40, 33.82, -84.34, 33.88)
    decisions = classify_stores(
        [
            _feature("1", Point(-84.37, 33.85), name="Publix", brand="Publix"),
            _feature(
                "2",
                _offset(-84.37, 33.85, 40, 0),
                name="Trader Joe's",
                brand="Trader Joe's",
            ),
        ],
        study,
        "EPSG:32616",
        75,
        (),
    )
    assert all(item.inclusion == "selected" for item in decisions)
    assert "names differ" in decisions[0].review_note


def test_outside_and_unnamed_candidates_are_excluded() -> None:
    study = box(-84.38, 33.84, -84.36, 33.86)
    decisions = classify_stores(
        [
            _feature("1", Point(-84.37, 33.85)),
            _feature("2", Point(-84.20, 33.70), name="Far Store", brand="Far Store"),
            _feature("3", Point(-84.371, 33.851), name=None, brand=None, address=None),
        ],
        study,
        "EPSG:32616",
        75,
        (),
    )
    by_id = {item.feature.osm_id: item for item in decisions}
    assert by_id["1"].inclusion == "selected"
    assert by_id["2"].verification_status == "excluded_outside"
    assert by_id["3"].verification_status == "excluded_insufficient_identity"


def test_study_geometry_requires_every_selected_name() -> None:
    raw = {
        "features": [
            {
                "properties": {"NAME": "North Buckhead"},
                "geometry": box(-84.38, 33.86, -84.36, 33.88).__geo_interface__,
            }
        ]
    }
    with pytest.raises(Exception, match="missing"):
        build_study_geometry(raw, "NAME", ("North Buckhead", "Buckhead Village"))


def test_confirmation_cannot_name_a_store_that_was_not_downloaded() -> None:
    from utils.config import ConfirmedStore

    study = box(-84.38, 33.84, -84.36, 33.86)
    confirmation = ConfirmedStore(
        osm_type="node",
        osm_id="999",
        source_title="Example locator",
        source_url="https://example.com/stores",
        date_accessed="2026-11-30",
        note="Checked the public store page.",
    )
    with pytest.raises(ValueError, match="not in the downloaded"):
        classify_stores(
            [_feature("1", Point(-84.37, 33.85))],
            study,
            "EPSG:32616",
            75,
            (confirmation,),
        )
