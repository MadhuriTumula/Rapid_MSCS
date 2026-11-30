"""Clean supermarket candidates.

The cleaner does not add stores, names, brands, or addresses. It classifies
records that were already retrieved and explains every exclusion.
"""

from dataclasses import dataclass

from pyproj import Transformer
from shapely.geometry import Point
from shapely.geometry.base import BaseGeometry

from utils.config import ConfirmedStore


@dataclass(frozen=True)
class StoreFeature:
    osm_type: str
    osm_id: str
    name: str | None
    brand: str | None
    operator: str | None
    address: str | None
    geometry: BaseGeometry


@dataclass(frozen=True)
class StoreDecision:
    feature: StoreFeature
    latitude: float | None
    longitude: float | None
    verification_status: str
    inclusion: str
    duplicate_of: str | None
    distance_to_match_m: float | None
    review_note: str


def format_address(tags: dict[str, str]) -> str | None:
    """Join OSM address tags that are present. Missing parts stay missing."""
    number = _blank_to_none(tags.get("addr:housenumber"))
    street = _blank_to_none(tags.get("addr:street"))
    city = _blank_to_none(tags.get("addr:city"))
    postcode = _blank_to_none(tags.get("addr:postcode"))
    line = " ".join(part for part in (number, street) if part)
    locality = " ".join(part for part in (city, postcode) if part)
    parts = [part for part in (line, locality) if part]
    if not parts:
        return None
    return ", ".join(parts)


def normalize_name(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = "".join(character.lower() if character.isalnum() else " " for character in value)
    collapsed = " ".join(cleaned.split())
    return collapsed or None


def classify_stores(
    features: list[StoreFeature],
    study_area: BaseGeometry,
    analysis_crs: str,
    duplicate_distance_meters: float,
    confirmations: tuple[ConfirmedStore, ...] = (),
    retailer_exclusions: tuple[ConfirmedStore, ...] = (),
    unresolved_checks: tuple[ConfirmedStore, ...] = (),
) -> list[StoreDecision]:
    """Classify every candidate. The result is ordered by OSM type and id."""
    transformer = Transformer.from_crs("EPSG:4326", analysis_crs, always_xy=True)
    confirmation_by_id = {(item.osm_type, item.osm_id): item for item in confirmations}
    exclusion_by_id = {(item.osm_type, item.osm_id): item for item in retailer_exclusions}
    unresolved_by_id = {(item.osm_type, item.osm_id): item for item in unresolved_checks}
    overlap = set(confirmation_by_id) & set(exclusion_by_id) | set(confirmation_by_id) & set(
        unresolved_by_id
    ) | set(exclusion_by_id) & set(unresolved_by_id)
    if overlap:
        raise ValueError(f"A store cannot be in more than one retailer-evidence list: {sorted(overlap)}")
    prepared: list[dict[str, object]] = []
    for feature in features:
        point = _representative_point(feature.geometry)
        projected = _project_point(point, transformer) if point is not None else None
        inside = point is not None and study_area.covers(point)
        prepared.append(
            {
                "feature": feature,
                "point": point,
                "projected": projected,
                "inside": inside,
                "valid": point is not None and feature.geometry.is_valid,
            }
        )

    kept: list[dict[str, object]] = []
    duplicate_of: dict[tuple[str, str], tuple[str, float]] = {}
    ordered = sorted(prepared, key=_keep_sort_key)
    for item in ordered:
        feature = item["feature"]
        assert isinstance(feature, StoreFeature)
        if not item["valid"] or not item["inside"] or item["projected"] is None:
            continue
        match = _duplicate_match(item, kept, duplicate_distance_meters)
        if match is None:
            kept.append(item)
            continue
        other = match["feature"]
        assert isinstance(other, StoreFeature)
        distance = _distance(item["projected"], match["projected"])
        duplicate_of[(feature.osm_type, feature.osm_id)] = (
            _store_id(other),
            distance,
        )

    decisions: list[StoreDecision] = []
    seen_ids = {(item.osm_type, item.osm_id) for item in features}
    for label, records in (
        ("Confirmed", confirmation_by_id),
        ("Excluded", exclusion_by_id),
        ("Unresolved", unresolved_by_id),
    ):
        for key, record in records.items():
            if key not in seen_ids:
                raise ValueError(
                    f"{label} store {record.osm_type}/{record.osm_id} "
                    "is not in the downloaded candidates"
                )

    proximity_notes = _proximity_notes(kept, duplicate_distance_meters)
    for item in sorted(prepared, key=lambda row: _identity(row["feature"])):
        feature = item["feature"]
        assert isinstance(feature, StoreFeature)
        identity = (feature.osm_type, feature.osm_id)
        point = item["point"]
        latitude = point.y if isinstance(point, Point) else None
        longitude = point.x if isinstance(point, Point) else None
        note_parts: list[str] = []
        duplicate = duplicate_of.get(identity)
        if not item["valid"]:
            status = "excluded_invalid"
            inclusion = "excluded"
            note_parts.append("The geometry is empty or invalid, so no representative point was used.")
        elif not item["inside"]:
            status = "excluded_outside"
            inclusion = "excluded"
            note_parts.append("The representative point is outside the study polygon.")
        elif duplicate is not None:
            status = "excluded_duplicate"
            inclusion = "excluded"
            note_parts.append(
                f"Treated as a duplicate of {duplicate[0]} at {duplicate[1]:.1f} m."
            )
        elif identity in exclusion_by_id:
            status = "excluded_retailer_record"
            inclusion = "excluded"
            evidence = exclusion_by_id[identity]
            note_parts.append(
                "Retailer record from "
                f"{evidence.source_title} on {evidence.date_accessed}. {_one_line(evidence.note)}"
            )
        elif identity in confirmation_by_id:
            status = "confirmed"
            inclusion = "selected"
            confirmation = confirmation_by_id[identity]
            note_parts.append(
                f"Matched to {confirmation.source_title} on {confirmation.date_accessed}. "
                f"{_one_line(confirmation.note)}"
            )
        elif feature.name is None and feature.brand is None:
            status = "excluded_insufficient_identity"
            inclusion = "excluded"
            note_parts.append(
                "OSM shop=supermarket record has neither a name nor a brand, so the identity is not usable."
            )
        else:
            status = "potential"
            inclusion = "selected"
            if identity in unresolved_by_id:
                evidence = unresolved_by_id[identity]
                note_parts.append(
                    "Checked "
                    f"{evidence.source_title} on {evidence.date_accessed}. {_one_line(evidence.note)}"
                )
            else:
                note_parts.append(
                    "Inside the study polygon with an OSM name or brand. Not checked against a retailer locator."
                )
        if identity in proximity_notes and inclusion == "selected":
            note_parts.append(proximity_notes[identity])
        decisions.append(
            StoreDecision(
                feature=feature,
                latitude=latitude,
                longitude=longitude,
                verification_status=status,
                inclusion=inclusion,
                duplicate_of=duplicate[0] if duplicate else None,
                distance_to_match_m=duplicate[1] if duplicate else None,
                review_note=" ".join(note_parts),
            )
        )
    selected_ids = {
        (decision.feature.osm_type, decision.feature.osm_id)
        for decision in decisions
        if decision.inclusion == "selected"
    }
    for key, confirmation in confirmation_by_id.items():
        if key not in selected_ids:
            raise ValueError(
                "Confirmed store "
                f"{confirmation.osm_type}/{confirmation.osm_id} was excluded, so the confirmation was not applied"
            )
    return decisions


def _representative_point(geometry: BaseGeometry) -> Point | None:
    if geometry.is_empty or not geometry.is_valid:
        return None
    point = geometry.representative_point()
    if point.is_empty or point.geom_type != "Point":
        return None
    return point


def _project_point(point: Point, transformer: Transformer) -> Point:
    x_coord, y_coord = transformer.transform(point.x, point.y)
    return Point(x_coord, y_coord)


def _keep_sort_key(item: dict[str, object]) -> tuple[object, ...]:
    feature = item["feature"]
    assert isinstance(feature, StoreFeature)
    return (-_completeness(feature), _geometry_rank(feature.geometry), feature.osm_type, feature.osm_id)


def _completeness(feature: StoreFeature) -> int:
    score = 0
    if feature.brand:
        score += 4
    if feature.address:
        score += 2
    if feature.name:
        score += 1
    if feature.operator:
        score += 1
    return score


def _geometry_rank(geometry: BaseGeometry) -> int:
    if geometry.geom_type in {"Polygon", "MultiPolygon"}:
        return 0
    return 1


def _duplicate_match(
    item: dict[str, object],
    kept: list[dict[str, object]],
    duplicate_distance_meters: float,
) -> dict[str, object] | None:
    feature = item["feature"]
    assert isinstance(feature, StoreFeature)
    for other_item in kept:
        other = other_item["feature"]
        assert isinstance(other, StoreFeature)
        distance = _distance(item["projected"], other_item["projected"])
        if distance > duplicate_distance_meters:
            continue
        if _same_named_place(feature, other) or _unnamed_near_named(feature, other):
            return other_item
    return None


def _same_named_place(left: StoreFeature, right: StoreFeature) -> bool:
    left_name = normalize_name(left.name)
    right_name = normalize_name(right.name)
    if left_name is not None and left_name == right_name:
        return True
    if left.brand and right.brand and normalize_name(left.brand) == normalize_name(right.brand):
        if left_name is None or right_name is None:
            return False
        return left_name in right_name or right_name in left_name
    return False


def _unnamed_near_named(candidate: StoreFeature, kept: StoreFeature) -> bool:
    candidate_named = candidate.name is not None or candidate.brand is not None
    kept_named = kept.name is not None or kept.brand is not None
    return (not candidate_named) and kept_named


def _distance(left: object, right: object) -> float:
    assert isinstance(left, Point)
    assert isinstance(right, Point)
    return float(left.distance(right))


def _proximity_notes(
    kept: list[dict[str, object]],
    duplicate_distance_meters: float,
) -> dict[tuple[str, str], str]:
    notes: dict[tuple[str, str], list[str]] = {}
    for index, left_item in enumerate(kept):
        left = left_item["feature"]
        assert isinstance(left, StoreFeature)
        for right_item in kept[index + 1 :]:
            right = right_item["feature"]
            assert isinstance(right, StoreFeature)
            if _same_named_place(left, right):
                continue
            distance = _distance(left_item["projected"], right_item["projected"])
            if distance > duplicate_distance_meters:
                continue
            text = (
                f"Representative point is {distance:.1f} m from {_store_id(right)}; "
                "the names differ, so both records are retained."
            )
            reverse = (
                f"Representative point is {distance:.1f} m from {_store_id(left)}; "
                "the names differ, so both records are retained."
            )
            notes.setdefault((left.osm_type, left.osm_id), []).append(text)
            notes.setdefault((right.osm_type, right.osm_id), []).append(reverse)
    return {key: " ".join(parts) for key, parts in notes.items()}


def _identity(feature: object) -> tuple[str, str]:
    assert isinstance(feature, StoreFeature)
    return (feature.osm_type, feature.osm_id)


def _store_id(feature: StoreFeature) -> str:
    return f"osm-{feature.osm_type}-{feature.osm_id}"


def _one_line(value: str) -> str:
    return " ".join(value.split())


def _blank_to_none(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    return stripped or None
