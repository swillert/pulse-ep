"""Check triangle-band integration against exact rational polygon clipping."""

import argparse
import json
import random
from fractions import Fraction
from pathlib import Path

import numpy as np

from pulse_ep.core.surface_area import linear_interval_areas


def cut(polygon, threshold, lower_edge):
    """Intersect a polygon with a closed half-plane in (x,y,voltage) space."""
    clipped = []
    for p, q in zip(polygon, polygon[1:] + polygon[:1], strict=False):
        inside_p = p[2] >= threshold if lower_edge else p[2] <= threshold
        inside_q = q[2] >= threshold if lower_edge else q[2] <= threshold
        if inside_p:
            clipped.append(p)
        if inside_p != inside_q:
            weight = (threshold - p[2]) / (q[2] - p[2])
            clipped.append(tuple(a + weight * (b - a) for a, b in zip(p, q, strict=False)))
    return clipped


def exact_area(values, lower, upper):
    # The 1 cm by 1 cm right triangle has 0.5 cm² area.
    polygon = [
        (x, y, Fraction(v)) for (x, y), v in zip(((0, 0), (1, 0), (0, 1)), values, strict=False)
    ]
    for bound, lower_edge in ((lower, True), (upper, False)):
        polygon = cut(polygon, Fraction(bound), lower_edge)
    twice_area = sum(
        p[0] * q[1] - q[0] * p[1] for p, q in zip(polygon, polygon[1:] + polygon[:1], strict=False)
    )
    return abs(Fraction(twice_area, 2))


def run(count, seed):
    rng = random.Random(seed)
    max_abs = max_relative = 0.0
    positive = 0
    for i in range(count):
        # Include repeated vertex values, exact ties, adjacent representable
        # cutoffs and dyadic voltages spread over many binary orders of magnitude.
        scale = 2.0 ** rng.randint(-100, 100)
        values = [rng.randint(-1000, 1000) * scale for _ in range(3)]
        if i % 6 == 0:
            values[1] = values[0]
        lo, mid, hi = sorted(values)
        if i % 5 == 0:
            lower, upper = hi - (hi - mid) * 2.0**-25, hi
        elif i % 5 == 1:
            lower, upper = lo, lo + (mid - lo) * 2.0**-25
        elif i % 5 == 2:
            lower = float(np.nextafter(mid, -np.inf))
            upper = float(np.nextafter(mid, np.inf))
        elif i % 5 == 3:
            lower, upper = sorted(rng.randint(-1200, 1200) * scale for _ in range(2))
        else:
            lower, upper = lo, hi
        reference = float(exact_area(values, lower, upper))
        actual = linear_interval_areas(np.array([values]), [50.0], [(lower, upper)])[0]
        error = abs(reference - actual)
        max_abs = max(max_abs, error)
        if reference:
            positive += 1
            max_relative = max(max_relative, error / reference)
            if actual <= 0 or error / reference > 5e-14:
                raise AssertionError((i, values, lower, upper, reference, actual))
        elif actual != 0:
            raise AssertionError((i, values, lower, upper, reference, actual))
    return dict(
        seed=seed,
        triangles=count,
        positive_reference_areas=positive,
        positive_areas_lost=0,
        maximum_abs_error_cm2=max_abs,
        maximum_relative_error=max_relative,
    )


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("output", type=Path)
    args.add_argument("--count", type=int, default=30000)
    args.add_argument("--seed", type=int, default=20261111)
    config = args.parse_args()
    if config.count < 1:
        args.error("--count must be positive.")
    result = run(config.count, config.seed)
    config.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
