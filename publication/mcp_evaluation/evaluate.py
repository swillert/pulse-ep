"""Compare repeated MCP calls, direct REST and independent array calculations.

Run from a source checkout with pulse-ep[server,mcp] installed:
    python publication/mcp_evaluation/evaluate.py --output results.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import platform
from contextlib import redirect_stdout
from importlib.metadata import version
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from fixture import deployment
from host import call, session

FIELD = "voltage_bipolar"
INTERVALS = [(0, 0.5), (0.8, 1.6), (100, 101)]
THRESHOLDS = [5, 7]
TOL = 1e-10


def reference_area(ep, interval, distance):
    """Brute-force nearest-vertex projection and cross-product area, without VTK or a KD-tree."""
    vertices, faces = np.asarray(ep.vertices), np.asarray(ep.triangles)
    points = np.asarray([p.position for p in ep.measurement_points])
    projection = ((points[:, None] - vertices) ** 2).sum(axis=-1).argmin(axis=1)
    squared = ((vertices[:, None] - vertices[projection]) ** 2).sum(axis=-1).min(axis=1)
    voltage = np.where(squared <= distance**2, ep.scalar_fields[FIELD].values, np.nan)[faces]
    count = np.isfinite(voltage).sum(axis=1)
    means = np.divide(
        np.nansum(voltage, axis=1), count, where=count > 0, out=np.full(len(faces), np.nan)
    )
    abc = vertices[faces]
    areas_cm2 = np.linalg.norm(np.cross(abc[:, 1] - abc[:, 0], abc[:, 2] - abc[:, 0]), axis=1) / 200
    return float(areas_cm2[(means >= interval[0]) & (means <= interval[1])].sum())


def reference_difference(a, b):
    source = np.asarray(b.vertices)
    nearest = [np.square(source - point).sum(axis=1).argmin() for point in a.vertices]
    diff = a.scalar_fields[FIELD].values - b.scalar_fields[FIELD].values[nearest]
    return {"mean": float(np.nanmean(diff)), "n": int(np.isfinite(diff).sum())}


def make_cases(rest, headers, decoded):
    checks = []
    for (map_id, ep), interval, distance in product(decoded.items(), INTERVALS, THRESHOLDS):
        args = dict(
            map_id=map_id,
            scalar_name=FIELD,
            min_value=interval[0],
            max_value=interval[1],
            distance=distance,
        )
        response = rest.post(
            "/calculate_areas_for_intervals",
            headers=headers,
            json=dict(map_id=map_id, scalar_name=FIELD, intervals=[interval], distance=distance),
        )
        response.raise_for_status()
        checks.append(
            dict(
                tool="area_of_range",
                arguments=args,
                rest=response.json()["areas"][0],
                reference=reference_area(ep, interval, distance),
            )
        )
    for a, b in ((1, 2), (2, 1)):
        args = dict(map_a_id=a, map_b_id=b, scalar_name=FIELD, metric="euclidean")
        response = rest.post("/api/compare", headers=headers, json={**args, "include_delta": False})
        response.raise_for_status()
        stats = response.json()["stats"]
        checks.append(
            dict(
                tool="compare_maps",
                arguments=args,
                rest={k: stats[k] for k in ("n", "mean")},
                reference=reference_difference(decoded[a], decoded[b]),
            )
        )
    for map_id, lower, upper, distance, field, code in (
        (2, 20, 50, 5, "activation_time", 400),
        (997, 0, 0.5, 5, FIELD, 404),
        (1, 0.5, 0, 5, FIELD, 400),
        (2, 0, 0.5, -1, FIELD, 400),
    ):
        args = dict(
            map_id=map_id, min_value=lower, max_value=upper, distance=distance, scalar_name=field
        )
        r = rest.post(
            "/calculate_areas_for_intervals",
            headers=headers,
            json=dict(
                map_id=map_id, intervals=[[lower, upper]], distance=distance, scalar_name=field
            ),
        )
        checks.append(
            dict(
                tool="area_of_range",
                arguments=args,
                reference_status=code,
                rest_status=r.status_code,
            )
        )
    return checks


async def evaluate(repeats):
    with TemporaryDirectory() as tmp, deployment(Path(tmp)) as (_, rest, headers, decoded):
        checks = make_cases(rest, headers, decoded)
    for row in checks:
        row["mcp"] = []
    for _ in range(repeats):
        async with session() as connection:
            for row in checks:
                reply = await call(connection, row["tool"], row["arguments"])
                if "reference_status" in row:
                    value = reply["error"] and f"-> {row['reference_status']}:" in reply["message"]
                elif reply["error"]:
                    value = reply
                elif row["tool"] == "area_of_range":
                    value = reply["result"]["area"]
                else:
                    value = {k: reply["result"]["stats"][k] for k in ("n", "mean")}
                row["mcp"].append(value)
    for row in checks:
        if "reference_status" in row:
            row["passed"] = row["rest_status"] == row["reference_status"] and all(
                v is True for v in row["mcp"]
            )
        elif row["tool"] == "area_of_range":
            row["passed"] = all(v == row["rest"] for v in row["mcp"]) and math.isclose(
                row["rest"], row["reference"], rel_tol=0, abs_tol=TOL
            )
        else:
            row["passed"] = (
                all(v == row["rest"] for v in row["mcp"])
                and row["rest"]["n"] == row["reference"]["n"]
                and math.isclose(
                    row["rest"]["mean"], row["reference"]["mean"], rel_tol=0, abs_tol=TOL
                )
            )
    return {
        "versions": {
            k: version(k)
            for k in ("pulse-ep", "numpy", "pyvista", "vtk", "mcp", "Flask", "sqlalchemy")
        },
        "python": platform.python_version(),
        "stdio_sessions": repeats,
        "absolute_tolerance": TOL,
        "checks": checks,
    }


if __name__ == "__main__":
    import sys

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if args.repeats <= 0:
        parser.error("The repeat count must be positive.")
    with redirect_stdout(sys.stderr):
        report = asyncio.run(evaluate(args.repeats))
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(
        sum(r["passed"] for r in report["checks"]),
        "of",
        len(report["checks"]),
        "specifications passed",
    )
    sys.exit(0 if all(r["passed"] for r in report["checks"]) else 1)
