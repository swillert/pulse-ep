"""Scalar-band areas on triangulated surfaces."""

import math
from numbers import Real

import numpy as np

AREA_METHODS = ("triangle_mean", "piecewise_linear", "openep")


def checked_distance(distance, *, allow_infinite: bool = False):
    """The measurement-distance threshold in mm as a float, or ``None`` for no mask.

    One rule for every entry point — ``EPMap.calculate_areas_for_intervals``,
    ``POST /calculate_areas_for_intervals`` and ``POST /save_report``: ``None``
    or a nonnegative real number. Booleans and strings are refused rather than
    read as 1 mm or parsed. The REST bodies also refuse a non-finite number,
    which JSON cannot carry; the Python method passes ``allow_infinite`` and
    keeps positive infinity as "every vertex of a map that has measurement
    positions".

    :raises ValueError: for anything else.
    """
    if distance is None:
        return None
    message = "The measurement-distance threshold must be a nonnegative number or None."
    if isinstance(distance, (bool, np.bool_)) or not isinstance(distance, Real):
        raise ValueError(message)
    try:
        value = float(distance)
    except OverflowError:
        value = math.inf
    if math.isnan(value) or value < 0 or (math.isinf(value) and not allow_infinite):
        raise ValueError(message)
    return value


def linear_interval_areas(face_values, areas_mm2, intervals):
    """Integrate bands of a barycentrically interpolated scalar on complete faces.

    On a nonconstant face, the area density is linear on either side of the
    middle vertex value. Integrating each branch directly preserves narrow
    bands in either tail. Constant faces use the triangle_mean bin boundaries.
    """
    face_values = np.asarray(face_values, dtype=np.float64)
    finite = np.isfinite(face_values).all(axis=1)
    low, mid, high = np.sort(face_values[finite], axis=1).T
    areas_cm2 = np.asarray(areas_mm2, dtype=np.float64)[finite] / 100.0
    # Halving only faces whose full scalar span would overflow preserves the
    # ratios of their scalar differences, even for opposite-sign extrema.
    max_float = np.finfo(np.float64).max
    scale_down = (low < 0) & (high > max_float + np.minimum(low, 0.0))
    flat = low == high
    last = max((hi for _, hi in intervals), default=None)

    def band_fraction(lo, hi):
        upper = low <= hi if hi == last else low < hi
        full = ~flat & (lo <= low) & (high <= hi)
        fraction = (full | (flat & (lo <= low) & upper)).astype(float)
        for start, stop, zero_at in ((low, mid, low), (mid, high, high)):
            left = np.maximum(lo, start)
            right = np.minimum(hi, stop)
            active = ~full & (right > left)
            if not np.any(active):
                continue
            left, right = left[active], right[active]
            start_active, stop_active = start[active], stop[active]
            origin = zero_at[active]
            span_start, span_stop = low[active], high[active]
            if np.any(scale_down[active]):
                scale = np.where(scale_down[active], 0.5, 1.0)
                left, right = left * scale, right * scale
                start_active, stop_active = start_active * scale, stop_active * scale
                origin = origin * scale
                span_start, span_stop = span_start * scale, span_stop * scale
            width = stop_active - start_active
            # The density rises from zero at the low vertex and falls to zero
            # at the high vertex. At the middle value its height is 2 / span.
            left_height = np.abs(left - origin) / width
            right_height = np.abs(right - origin) / width
            span = span_stop - span_start
            fraction[active] += ((right - left) / span) * (left_height + right_height)
        return np.clip(fraction, 0.0, 1.0)

    return [float(np.sum(areas_cm2 * band_fraction(lo, hi))) for lo, hi in intervals]


def openep_interval_areas(face_values, areas_mm2, intervals):
    """Whole faces strictly inside each band, as in OpenEP's getLowVoltageArea.

    The reference is openep-core c808521 (method='map'). Its trVertToFaceData
    uses MATLAB mean across all three vertices and each threshold is strict.
    An excluded boundary is never assigned to a neighbouring interval.
    """
    face_values = np.asarray(face_values, dtype=np.float64)
    complete = np.isfinite(face_values).all(axis=1)
    means = np.mean(face_values[complete], axis=1, dtype=np.float64)
    areas = np.asarray(areas_mm2, dtype=np.float64)[complete]
    return [float(np.sum(areas[(lo < means) & (means < hi)]) / 100.0) for lo, hi in intervals]
