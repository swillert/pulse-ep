"""Compare three low-voltage area rules on the two distributable vendor fixtures."""

import json
import sys
from contextlib import redirect_stdout
from pathlib import Path

from pulse_ep.core.importers.base import commit_plan, detect_vendor, prepare_plan
from pulse_ep.core.importers.source import source_for

if __name__ == "__main__":
    fixtures = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "synthetic"
    results = []
    for vendor in ("carto", "ensite"):
        source = source_for(fixtures / vendor / "synthetic_study")
        reader = detect_vendor(source)
        if reader is None or reader.name != vendor:
            raise ValueError(f"Could not open the synthetic {vendor} export")
        with redirect_stdout(sys.stderr):
            studies = commit_plan(reader, prepare_plan(reader, source), source)
        (epmap,) = [m for study in studies for m in study.epmaps]
        for distance in (None, 5.0):
            for method in ("openep", "piecewise_linear", "triangle_mean"):
                # The second bin assigns an exact 0.5 to the upper bin in the contour and legacy rules.
                areas = epmap.calculate_areas_for_intervals(
                    [(0.0, 0.5), (0.5, float("inf"))],
                    scalar_name="voltage_bipolar",
                    distance=distance,
                    method=method,
                )
                results.append(
                    {
                        "vendor": vendor,
                        "method": method,
                        "distance_mm": distance,
                        "low_voltage_cm2": areas[0],
                    }
                )
    print(json.dumps(results, indent=2, allow_nan=False))
