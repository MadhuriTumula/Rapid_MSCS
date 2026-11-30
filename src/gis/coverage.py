"""Area-weighted population estimates inside a mask.

Block groups extend outside the study polygon. The estimate gives each block
group a share of its ACS population equal to the share of its land area inside
the mask. It is not a census count for the mask.
"""

import math

import geopandas as gpd
from shapely import make_valid
from shapely.geometry.base import BaseGeometry

STORAGE_CRS = "EPSG:4326"


def area_weighted_total(
    block_groups: gpd.GeoDataFrame,
    mask: BaseGeometry,
    analysis_crs: str,
    value_column: str,
    status_column: str,
) -> tuple[float, int]:
    """Return the area-weighted total and the number of block groups skipped.

    A block group is skipped when the ACS status is not ``reported``. Its
    population is not replaced with zero or with a neighbor's value.
    """
    projected = block_groups.to_crs(analysis_crs)
    mask_projected = make_valid(
        gpd.GeoSeries([mask], crs=STORAGE_CRS).to_crs(analysis_crs).iloc[0]
    )
    total = 0.0
    skipped = 0
    for row in projected.itertuples(index=False):
        geometry = make_valid(row.geometry)
        area = float(geometry.area)
        if area <= 0:
            continue
        status = getattr(row, status_column)
        value = getattr(row, value_column)
        number = _reported(value, status)
        if number is None:
            skipped += 1
            continue
        overlap = make_valid(geometry.intersection(mask_projected))
        total += number * (float(overlap.area) / area)
    return total, skipped


def _reported(value: object, status: object) -> float | None:
    if status != "reported":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(number) or number < 0:
        return None
    return number
