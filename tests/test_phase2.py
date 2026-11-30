"""Phase 2 calculations that do not download OSM or Census files."""

import pytest

from preprocessing.buildings import classification_reason, is_residential
from preprocessing.census_values import block_group_geoid, parse_census_value
from preprocessing.network import (
    edge_speed_and_time,
    parse_maxspeed_kph,
    travel_time_seconds,
)
from utils.config import load_project

RESIDENTIAL = ("house", "apartments", "residential")
USES = ("residential",)


def test_travel_time_uses_speed_and_length() -> None:
    # 36 km/h is 10 m/s, so 3,600 m takes 360 seconds.
    assert travel_time_seconds(3600, 36) == pytest.approx(360)
    with pytest.raises(Exception):
        travel_time_seconds(100, 0)


def test_maxspeed_parses_metric_imperial_and_unusable_text() -> None:
    assert parse_maxspeed_kph("50") == 50
    assert parse_maxspeed_kph("30 mph") == pytest.approx(30 * 1.609344)
    assert parse_maxspeed_kph("signals") is None
    assert parse_maxspeed_kph(["55 mph", "45 mph"]) == pytest.approx(45 * 1.609344)


def test_missing_maxspeed_uses_the_fallback_and_records_the_source() -> None:
    speed, source, seconds = edge_speed_and_time(1000, None, "residential", {"residential": 30, "default": 20})
    assert speed == 30
    assert source == "assumed_fallback"
    assert seconds == pytest.approx(travel_time_seconds(1000, 30))
    osm_speed, osm_source, _seconds = edge_speed_and_time(1000, "40", "residential", {"default": 20})
    assert osm_speed == 40
    assert osm_source == "osm_maxspeed"


def test_generic_building_tag_is_not_residential() -> None:
    assert is_residential({"building": "house"}, RESIDENTIAL, USES)
    assert is_residential({"building": "yes", "building:use": "residential"}, RESIDENTIAL, USES)
    assert not is_residential({"building": "yes"}, RESIDENTIAL, USES)
    assert classification_reason({"building": "retail"}, RESIDENTIAL, USES) == "nonresidential_building_tag"
    assert classification_reason({"building": "yes"}, RESIDENTIAL, USES) == "building_yes_without_residential_use"


def test_census_special_values_stay_unmeasured() -> None:
    reported = parse_census_value("735")
    assert reported.parsed == 735
    assert reported.status == "reported"
    missing = parse_census_value("-666666666")
    assert missing.parsed is None
    assert missing.raw == "-666666666"
    assert missing.status == "not_available"
    controlled = parse_census_value("-555555555")
    assert controlled.parsed is None
    assert controlled.status == "controlled_no_sampling_error"


def test_block_group_geoid_requires_the_county_prefix() -> None:
    prefix = "1500000US13121"
    assert block_group_geoid("1500000US131210001001", prefix) == "131210001001"
    assert block_group_geoid("1500000US130890001001", prefix) is None


def test_phase2_configuration_loads() -> None:
    from pathlib import Path

    config = load_project(Path(__file__).resolve().parents[1])
    assert config.geography.census_year == "2024"
    assert config.geography.tiger_year == "2024"
    assert config.geography.buffer_meters == 1000
    assert "default" in config.geography.fallback_speed_kph
    assert "house" in config.geography.residential_values
