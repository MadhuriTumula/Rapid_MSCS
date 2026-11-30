"""Operational zones from a seeded k-means partition of synthetic households.

Household coordinates choose the cluster centers. Each block group then takes
the majority label of the households it contains, or the nearest center when
it contains none. The zone polygon is the union of those block groups inside
the study area, so the zones partition the study polygon rather than drawing
overlapping hulls around the points.
"""

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely import make_valid, unary_union
from shapely.geometry.base import BaseGeometry

from demand.randomness import seeded_generator
from utils.exceptions import ProjectError

STORAGE_CRS = "EPSG:4326"


def kmeans(
    points: np.ndarray,
    zone_count: int,
    generator: np.random.Generator,
    iterations: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Lloyd k-means with k-means++ initialization. Labels are deterministic for a seed."""
    coordinates = np.asarray(points, dtype=float)
    if coordinates.ndim != 2 or coordinates.shape[1] != 2:
        raise ProjectError("k-means expects two-dimensional coordinates")
    if not 1 <= zone_count <= len(coordinates):
        raise ProjectError("zone_count must be at least 1 and no larger than the number of points")
    if iterations < 1:
        raise ProjectError("k-means iterations must be positive")
    centers = _kmeans_plus_plus(coordinates, zone_count, generator)
    labels = np.zeros(len(coordinates), dtype=int)
    for _iteration in range(iterations):
        distances = ((coordinates[:, None, :] - centers[None, :, :]) ** 2).sum(axis=2)
        updated = distances.argmin(axis=1)
        for index in range(zone_count):
            members = coordinates[updated == index]
            if len(members) == 0:
                farthest = int(distances.min(axis=1).argmax())
                centers[index] = coordinates[farthest]
            else:
                centers[index] = members.mean(axis=0)
        if np.array_equal(updated, labels):
            labels = updated
            break
        labels = updated
    return labels, centers


def majority_label(labels: list[int]) -> int:
    """Most common label. A tie uses the smaller label."""
    if not labels:
        raise ProjectError("majority of an empty group is undefined")
    counts: dict[int, int] = {}
    for label in labels:
        counts[int(label)] = counts.get(int(label), 0) + 1
    return min(counts, key=lambda label: (-counts[label], label))


def label_block_groups(
    household_labels_by_group: list[list[int]],
    centroids: np.ndarray,
    centers: np.ndarray,
) -> np.ndarray:
    """Label block groups and repair any zone that received no block group."""
    if len(household_labels_by_group) != len(centroids):
        raise ProjectError("each block group needs a centroid and a household-label list")
    nearest = ((centroids[:, None, :] - centers[None, :, :]) ** 2).sum(axis=2).argmin(axis=1)
    labels = np.empty(len(centroids), dtype=int)
    for index, members in enumerate(household_labels_by_group):
        labels[index] = majority_label(members) if members else int(nearest[index])
    return repair_empty_zones(labels, centroids, centers)


def repair_empty_zones(labels: np.ndarray, centroids: np.ndarray, centers: np.ndarray) -> np.ndarray:
    """Move the closest donor block group into an empty zone without emptying the donor."""
    repaired = np.array(labels, dtype=int).copy()
    for zone in range(len(centers)):
        if np.any(repaired == zone):
            continue
        distances = ((centroids - centers[zone]) ** 2).sum(axis=1)
        moved = False
        for index in np.argsort(distances):
            donor = int(repaired[index])
            if int(np.sum(repaired == donor)) <= 1:
                continue
            repaired[index] = zone
            moved = True
            break
        if not moved:
            raise ProjectError("could not form the requested number of non-empty zones")
    return repaired


def build_zone_geometries(
    households: pd.DataFrame,
    block_groups: gpd.GeoDataFrame,
    study: BaseGeometry,
    *,
    analysis_crs: str,
    zone_count: int,
    iterations: int,
    seed: int,
    seed_offset: int,
) -> gpd.GeoDataFrame:
    """Dissolve block groups into ``zone_count`` study-area zones."""
    if households.empty:
        raise ProjectError("zones require synthetic households")
    points = gpd.GeoSeries(
        gpd.points_from_xy(households["longitude"], households["latitude"]),
        crs=STORAGE_CRS,
    ).to_crs(analysis_crs)
    coordinates = np.column_stack([points.x.to_numpy(), points.y.to_numpy()])
    labels, centers = kmeans(
        coordinates,
        zone_count,
        seeded_generator(seed, seed_offset),
        iterations,
    )
    by_group: dict[str, list[int]] = {}
    for geoid, label in zip(households["block_group"].map(_geoid), labels, strict=True):
        by_group.setdefault(geoid, []).append(int(label))
    pieces = _clipped_block_groups(block_groups, study, analysis_crs)
    known = {piece["geoid"] for piece in pieces}
    unknown = sorted(set(by_group) - known)
    if unknown:
        raise ProjectError(
            "synthetic households reference block groups that do not intersect the study area: "
            + ", ".join(unknown[:5])
        )
    centroids = np.array([piece["centroid"] for piece in pieces], dtype=float)
    group_labels = [by_group.get(piece["geoid"], []) for piece in pieces]
    zone_labels = label_block_groups(group_labels, centroids, centers)
    if set(int(label) for label in zone_labels) != set(range(zone_count)):
        raise ProjectError("zone construction did not keep every requested zone")
    rows = []
    projected_parts = []
    for zone_index in range(zone_count):
        members = [pieces[index] for index, label in enumerate(zone_labels) if int(label) == zone_index]
        union = make_valid(unary_union([member["geometry"] for member in members]))
        projected_parts.append(union)
        geoids = sorted(member["geoid"] for member in members)
        geoid_set = set(geoids)
        household_count = int(households["block_group"].map(_geoid).isin(geoid_set).sum())
        rows.append(
            {
                "zone_id": f"zone-{zone_index + 1:02d}",
                "cluster_index": zone_index,
                "household_count": household_count,
                "block_group_count": len(geoids),
                "block_group_geoids": ";".join(geoids),
                "storage_crs": STORAGE_CRS,
                "analysis_crs": analysis_crs,
                "data_class": "derived",
                "method": "household_kmeans",
                "geometry": gpd.GeoSeries([union], crs=analysis_crs).to_crs(STORAGE_CRS).iloc[0],
            }
        )
    _check_cover(projected_parts, study, analysis_crs)
    return gpd.GeoDataFrame(rows, geometry="geometry", crs=STORAGE_CRS)


def _clipped_block_groups(block_groups: gpd.GeoDataFrame, study: BaseGeometry, analysis_crs: str) -> list[dict]:
    projected = block_groups.to_crs(analysis_crs)
    study_projected = make_valid(gpd.GeoSeries([study], crs=STORAGE_CRS).to_crs(analysis_crs).iloc[0])
    pieces = []
    for _, row in projected.iterrows():
        intersection = make_valid(make_valid(row.geometry).intersection(study_projected))
        if intersection.is_empty or float(intersection.area) <= 0:
            continue
        centroid = intersection.centroid
        pieces.append(
            {
                "geoid": _geoid(row["block_group_geoid"]),
                "geometry": intersection,
                "centroid": (float(centroid.x), float(centroid.y)),
            }
        )
    if not pieces:
        raise ProjectError("no block group intersects the study area")
    return pieces


def _check_cover(parts: list, study: BaseGeometry, analysis_crs: str) -> None:
    study_projected = make_valid(gpd.GeoSeries([study], crs=STORAGE_CRS).to_crs(analysis_crs).iloc[0])
    covered = make_valid(unary_union(parts)).intersection(study_projected)
    gap = 1.0 - (float(covered.area) / float(study_projected.area))
    if gap > 0.05:
        raise ProjectError(f"zones leave {gap:.1%} of the study area uncovered")


def _geoid(value: object) -> str:
    text = str(value).strip()
    if text.endswith(".0"):
        text = text[:-2]
    return text


def _kmeans_plus_plus(points: np.ndarray, zone_count: int, generator: np.random.Generator) -> np.ndarray:
    first = int(generator.integers(0, len(points)))
    centers = [points[first].copy()]
    for _added in range(1, zone_count):
        distances = np.min(
            ((points[:, None, :] - np.vstack(centers)[None, :, :]) ** 2).sum(axis=2),
            axis=1,
        )
        total = float(distances.sum())
        if total <= 0:
            next_index = int(generator.integers(0, len(points)))
        else:
            probabilities = distances / total
            probabilities = probabilities / probabilities.sum()
            next_index = int(generator.choice(len(points), p=probabilities))
        centers.append(points[next_index].copy())
    return np.vstack(centers)
