"""Phase 4 service-area and store-assignment settings."""

from dataclasses import dataclass
from pathlib import Path

from utils.config import (
    _exact_keys,
    _mapping,
    _positive_number,
    _string,
)
from utils.data_classes import DataClass
from utils.exceptions import ConfigurationError
from utils.paths import resolve_inside

REQUIRED_THRESHOLDS = (10, 15, 20, 30)
OUTPUT_NAMES = {
    "travel_times": "store_household_travel_times.csv",
    "assignment": "household_store_assignment.csv",
    "service_areas": "store_service_areas.geojson",
    "coverage_summary": "coverage_summary.csv",
    "unserved": "unserved_households.csv",
    "service_map": "service_area_map.html",
    "coverage_chart": "coverage_comparison.html",
}


@dataclass(frozen=True)
class ServiceConfig:
    data_class: DataClass
    travel_time_thresholds_minutes: tuple[int, ...]
    assignment_threshold_minutes: int
    max_household_share: float
    underserved_household_share: float
    isochrone_edge_buffer_meters: float
    note: str
    output_paths: dict[str, str]

    def resolved_outputs(self, project_root: Path) -> dict[str, Path]:
        return {
            name: resolve_inside(project_root, relative, where=f"service.outputs.{name}")
            for name, relative in self.output_paths.items()
        }


def parse_service(raw: object, project_root: Path) -> ServiceConfig:
    """Validate ``config/service.yaml``."""
    data = _mapping(raw, "service.yaml")
    _exact_keys(
        data,
        {
            "data_class",
            "travel_time_thresholds_minutes",
            "assignment_threshold_minutes",
            "max_household_share",
            "underserved_household_share",
            "isochrone_edge_buffer_meters",
            "note",
            "outputs",
        },
        "service.yaml",
    )
    thresholds = _thresholds(data["travel_time_thresholds_minutes"])
    assignment = _hour_like_threshold(data["assignment_threshold_minutes"])
    if assignment not in thresholds:
        raise ConfigurationError(
            "assignment_threshold_minutes must be one of the travel-time thresholds"
        )
    share = _share(data["max_household_share"], "max_household_share")
    underserved = _share(data["underserved_household_share"], "underserved_household_share")
    buffer_meters = _positive_number(
        data["isochrone_edge_buffer_meters"], "isochrone_edge_buffer_meters"
    )
    if buffer_meters > 80:
        raise ConfigurationError(
            "isochrone_edge_buffer_meters must stay at or below 80 so the polygon remains a road corridor"
        )
    try:
        data_class = DataClass.parse(data["data_class"], where="service.yaml")
    except ValueError as exc:
        raise ConfigurationError(str(exc)) from exc
    if data_class is not DataClass.ASSUMED_INPUT:
        raise ConfigurationError("service.yaml data_class must be assumed_input")
    return ServiceConfig(
        data_class=data_class,
        travel_time_thresholds_minutes=thresholds,
        assignment_threshold_minutes=assignment,
        max_household_share=share,
        underserved_household_share=underserved,
        isochrone_edge_buffer_meters=buffer_meters,
        note=_string(data["note"], "service.note"),
        output_paths=_output_paths(data["outputs"], project_root),
    )


def _thresholds(value: object) -> tuple[int, ...]:
    if not isinstance(value, list) or [item for item in value] != list(REQUIRED_THRESHOLDS):
        raise ConfigurationError(
            "travel_time_thresholds_minutes must be 10, 15, 20, and 30, in that order"
        )
    return REQUIRED_THRESHOLDS


def _hour_like_threshold(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigurationError("assignment_threshold_minutes must be an integer")
    return value


def _share(value: object, where: str) -> float:
    number = _positive_number(value, where)
    if number > 1:
        raise ConfigurationError(f"{where} must be at most 1")
    return number


def _output_paths(raw: object, project_root: Path) -> dict[str, str]:
    data = _mapping(raw, "service.outputs")
    _exact_keys(data, set(OUTPUT_NAMES), "service.outputs")
    paths: dict[str, str] = {}
    for key, filename in OUTPUT_NAMES.items():
        relative = _string(data[key], f"service.outputs.{key}")
        if Path(relative).name != filename:
            raise ConfigurationError(f"service.outputs.{key} must be named {filename}")
        resolve_inside(project_root, relative, where=f"service.outputs.{key}")
        paths[key] = relative
    return paths
