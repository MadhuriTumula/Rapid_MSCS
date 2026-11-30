"""Synthetic household attributes drawn from ACS marginal tables.

Size and vehicle labels follow the shape of the published block-group cells.
They are scaled to the synthetic household count. The pairing of a size with a
vehicle on one row is only the order of those margins. It is not a joint
census microdata record. Income is the block-group median band. It is not a
person's income, and it does not change the demand weight.
"""

import math
from collections.abc import Sequence

from demand.allocation import expand_labels, largest_remainder

# 2024 ACS B11016 cells that add to household size.
# Family sizes start at 2. Nonfamily sizes start at 1.
SIZE_PARTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("1", ("B11016_E010",)),
    ("2", ("B11016_E003", "B11016_E011")),
    ("3", ("B11016_E004", "B11016_E012")),
    ("4", ("B11016_E005", "B11016_E013")),
    ("5", ("B11016_E006", "B11016_E014")),
    ("6", ("B11016_E007", "B11016_E015")),
    ("7_or_more", ("B11016_E008", "B11016_E016")),
)

# 2024 ACS B25044 owner and renter vehicle cells, added by vehicle count.
VEHICLE_PARTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("none", ("B25044_E003", "B25044_E010")),
    ("one", ("B25044_E004", "B25044_E011")),
    ("two", ("B25044_E005", "B25044_E012")),
    ("three", ("B25044_E006", "B25044_E013")),
    ("four", ("B25044_E007", "B25044_E014")),
    ("five_or_more", ("B25044_E008", "B25044_E015")),
)


def income_band_labels(breaks: Sequence[float]) -> tuple[str, ...]:
    """Name the bands created by ascending dollar breaks."""
    if not breaks:
        raise ValueError("income breaks are required")
    labels = [f"under_{int(breaks[0])}"]
    for left, right in zip(breaks, breaks[1:], strict=False):
        labels.append(f"{int(left)}_to_{int(right) - 1}")
    labels.append(f"{int(breaks[-1])}_or_more")
    return tuple(labels)


def income_band(median: object, status: object, breaks: Sequence[float]) -> tuple[str, str, str]:
    """Return the band, the basis, and the census status.

    A missing or special median stays unavailable. It is not replaced with a
    neighborhood average.
    """
    status_text = "" if status is None else str(status)
    if status_text != "reported" or _missing_number(median):
        basis = "unavailable"
        return "unavailable", basis, status_text or "missing"
    value = float(median)
    labels = income_band_labels(breaks)
    for limit, label in zip(breaks, labels[:-1], strict=False):
        if value < float(limit):
            return label, "block_group_median", status_text
    return labels[-1], "block_group_median", status_text


def margin_labels(row: object, parts: Sequence[tuple[str, tuple[str, ...]]], total: int) -> tuple[list[str], str]:
    """Scale one ACS margin to ``total`` synthetic households.

    An unreported cell makes the whole margin unavailable. A reported zero
    stays zero. The function does not fill a missing table with an even mix.
    """
    if total < 0:
        raise ValueError("household total cannot be negative")
    if total == 0:
        return [], "reported"
    weights: list[float] = []
    labels: list[str] = []
    for label, columns in parts:
        cell_total = 0.0
        for column in columns:
            value = _reported_cell(row, column)
            if value is None:
                return [""] * total, "incomplete_census_distribution"
            cell_total += value
        weights.append(cell_total)
        labels.append(label)
    if sum(weights) <= 0:
        return [""] * total, "zero_census_distribution"
    counts = largest_remainder(weights, total)
    return expand_labels(labels, counts), "reported"


def household_size_value(label: str) -> int | str:
    """Return the numeric size stored on a household row.

    ``7_or_more`` is stored as 7 because the census cell has no exact size.
    The label column keeps the open-ended category.
    """
    if label == "":
        return ""
    if label == "7_or_more":
        return 7
    return int(label)


def _reported_cell(row: object, column: str) -> float | None:
    parsed = _lookup(row, f"{column}_parsed")
    status = _lookup(row, f"{column}_status")
    if status != "reported" or _missing_number(parsed):
        return None
    value = float(parsed)
    if value < 0:
        return None
    return value


def _lookup(row: object, column: str) -> object:
    if isinstance(row, dict):
        return row.get(column)
    getter = getattr(row, "get", None)
    if getter is not None:
        return getter(column)
    return row[column]


def _missing_number(value: object) -> bool:
    if value is None or value == "":
        return True
    try:
        number = float(value)
    except (TypeError, ValueError):
        return True
    return math.isnan(number)
