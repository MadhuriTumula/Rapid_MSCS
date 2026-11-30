"""Seeded random streams for synthetic households, orders, and zones.

Each stream is a NumPy Generator built from the project seed plus a configured
offset. The offset is not added to the seed. It is a second SeedSequence
value, so the streams stay separate and repeatable.
"""

import numpy as np


def seeded_generator(seed: int, offset: int) -> np.random.Generator:
    """Return a Generator for one named stream."""
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        raise ValueError("seed must be a non-negative integer")
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise ValueError("offset must be a non-negative integer")
    return np.random.default_rng(np.random.SeedSequence([seed, offset]))
