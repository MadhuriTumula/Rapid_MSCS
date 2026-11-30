"""Integer allocation that follows a set of weights.

Census household totals are not integers after they are scaled by the share of
a block group inside the study polygon. Largest remainder turns those expected
values into whole households without dropping or inventing a fractional person.
"""

import math
from collections.abc import Sequence

from utils.exceptions import ProjectError


def largest_remainder(weights: Sequence[float], total: int) -> list[int]:
    """Split ``total`` items in proportion to ``weights``.

    The largest fractional parts receive the leftover units. Equal fractions
    go to the earlier index, so the result does not depend on dict order.
    """
    if isinstance(total, bool) or not isinstance(total, int) or total < 0:
        raise ProjectError("allocation total must be a non-negative integer")
    clean = [float(weight) if weight is not None and float(weight) > 0 else 0.0 for weight in weights]
    if total == 0:
        return [0 for _weight in clean]
    weight_sum = sum(clean)
    if weight_sum <= 0:
        raise ProjectError("allocation weights must include a positive value")
    raw = [total * weight / weight_sum for weight in clean]
    floors = [int(math.floor(value)) for value in raw]
    if sum(floors) > total:
        raise ProjectError("allocation floors exceeded the requested total")
    leftover = total - sum(floors)
    order = sorted(
        range(len(raw)),
        key=lambda index: (raw[index] - floors[index], -index),
        reverse=True,
    )
    for index in order[:leftover]:
        floors[index] += 1
    if sum(floors) != total:
        raise ProjectError("allocation did not use the requested total")
    return floors


def allocate_expected(expected: Sequence[float]) -> list[int]:
    """Round a list of expected counts and preserve the rounded sum."""
    clean = [float(value) if value is not None and float(value) > 0 else 0.0 for value in expected]
    total = int(math.floor(sum(clean) + 0.5))
    if total == 0:
        return [0 for _value in clean]
    return largest_remainder(clean, total)


def expand_labels(labels: Sequence[str], counts: Sequence[int]) -> list[str]:
    """Repeat each label by its count. The order follows ``labels``."""
    if len(labels) != len(counts):
        raise ProjectError("label and count lists must have the same length")
    expanded: list[str] = []
    for label, count in zip(labels, counts, strict=True):
        if count < 0:
            raise ProjectError("a label count cannot be negative")
        expanded.extend([label] * count)
    return expanded
