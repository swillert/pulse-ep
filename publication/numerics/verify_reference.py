"""Check the pulse-ep outputs against the standalone geometric reference."""

import argparse
import csv
import json
from pathlib import Path

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("results", type=Path)
p.add_argument("reference_json", type=Path)
args = p.parse_args()
expected = json.loads(args.reference_json.read_text())
raw = {(r["spacing"], r["phase"], r["field"]): r for r in expected["areas"]}
area = list(csv.DictReader((args.results / "analytic_area.csv").open()))
assert len(area) == 320
err = []
for r in area:
    target = raw[(float(r["spacing_mm"]), int(r["phase"]), r["field"])]
    name = {"triangle_mean": "mean_cm2", "piecewise_linear": "contour_cm2"}[r["method"]]
    err.append(abs(float(r["estimate_cm2"]) - target[name]))
dist = {(r["spacing"], r["shift"]): r for r in expected["registration"]}
reg = list(csv.DictReader((args.results / "registration.csv").open()))
eu = [r for r in reg if r["metric"] == "euclidean"]
assert len(eu) == 20 and len(reg) == 40
regerr = []
for r in eu:
    target = dist[(int(r["spacing_mm"]), int(r["shift_mm"]))]
    for op, key in (("rmse_mV", "rmse_mV"), ("p95_abs_mV", "p95_mV")):
        regerr.append(abs(float(r[op]) - target[key]))
assert max(err) < 1e-10 and max(regerr) < 1e-10
print(
    json.dumps(
        {
            "area_estimates_compared": len(err),
            "maximum_area_difference_cm2": max(err),
            "euclidean_conditions_compared": len(eu),
            "maximum_rmse_or_p95_difference_mV": max(regerr),
        },
        indent=2,
    )
)
