"""Replicate the same-map threshold checks on a private CARTO export (only aggregates are written)."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.io import savemat
from scipy.spatial import cKDTree

from pulse_ep import EPMap
from pulse_ep.core.importers.base import commit_plan, detect_vendor, prepare_plan
from pulse_ep.core.importers.source import source_for
from pulse_ep.core.openep import write_userdata

SCALAR = "voltage_bipolar"
BINS = [(0, 0.5), (0.5, np.inf)]


def quantify(m):
    v, f, s = np.asarray(m.vertices), np.asarray(m.triangles), m.get_scalar(SCALAR)
    area = np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1) / 200
    pos = m.measurement_positions()
    projected = np.unique(cKDTree(v).query(pos)[1])
    dist = cKDTree(v[projected]).query(v)[0]
    rows = []
    for radius in (None, 2, 5, 10, 20, 1000):
        vals = s.copy()
        if radius is not None:
            vals[dist > radius] = np.nan
        with np.errstate(invalid="ignore"):
            mean = vals[f].mean(axis=1)
        native_ref = np.sum(area[(mean > 0) & (mean < 0.5)])
        (strict_area,) = m.calculate_areas_for_intervals(
            [(0, 0.5)], SCALAR, distance=radius, method="openep"
        )
        np.testing.assert_allclose(strict_area, native_ref, rtol=0, atol=1e-10)
        lb = float(np.sum(area[mean == 0]))
        ub = float(np.sum(area[mean == 0.5]))
        low, high = m.calculate_areas_for_intervals(BINS, SCALAR, distance=radius)
        con_low, con_high = m.calculate_areas_for_intervals(
            BINS, SCALAR, distance=radius, method="piecewise_linear"
        )
        rows.append(
            {
                "radius_mm": radius,
                "finite_vertices": int(np.isfinite(vals).sum()),
                "triangles_some_missing": int(
                    (np.isfinite(vals[f]).sum(axis=1) == 1).sum()
                    + (np.isfinite(vals[f]).sum(axis=1) == 2).sum()
                ),
                "low_voltage_triangle_mean_cm2": low,
                "nonnegative_triangle_mean_cm2": low + high,
                "low_voltage_contour_cm2": con_low,
                "nonnegative_contour_cm2": con_low + con_high,
                "openep_rule_cm2": float(native_ref),
                "production_openep_cm2": strict_area,
                "exactly_0_face_mean_cm2": lb,
                "exactly_0_5_face_mean_cm2": ub,
            }
        )
    return {
        "vertices": len(v),
        "faces": len(f),
        "points": len(pos),
        "surface_area_cm2": float(area.sum()),
        "finite_bipolar_vertices": int(np.isfinite(s).sum()),
        "mean_voltage_mV": float(np.nanmean(s)),
        "median_voltage_mV": float(np.nanmedian(s)),
        "rows": rows,
    }


def load_clinical_maps(path):
    source = source_for(path)
    # Strip waveform payloads from the working set; the area calculation uses only meshes
    # and measurement locations. Directory and archive inputs use the same vendor importer.
    working = source_for(
        source.materialize(
            [n for n in source.list() if n.lower().endswith((".xml", ".mesh", ".mesh.gz"))]
        )
    )
    importer = detect_vendor(working)
    maps = [
        m
        for study in commit_plan(importer, prepare_plan(importer, working), working)
        for m in study.epmaps
        if m.vertices is not None and SCALAR in m.scalar_fields
    ]
    selected = []
    for count, expected_points in ((13545, 941), (10076, 101)):
        matches = [
            m
            for m in maps
            if len(m.vertices) == count and len(m.measurement_points) == expected_points
        ]
        if len(matches) != 1:
            raise ValueError(
                "Input must contain exactly one matching manuscript map per selection."
            )
        selected.append(matches[0])
    return selected


def run():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path, help="CARTO export directory or archive")
    p.add_argument("output", type=Path, help="Summary JSON; free of names and geometry")
    p.add_argument(
        "--private-mat-dir",
        type=Path,
        help="Optional local-only staging for native OpenEP",
    )
    args = p.parse_args()
    selected = load_clinical_maps(args.input)
    results = []
    for i, m in enumerate(selected):
        results.append(quantify(m))
        if args.private_mat_dir is not None:
            local = args.private_mat_dir
            local.mkdir(mode=0o700, parents=True, exist_ok=True)
            # Native OpenEP needs only geometry and the named surface voltage for these two operations.
            stripped = EPMap("test map", "local", vertices=m.vertices, triangles=m.triangles)
            stripped.register_scalar(SCALAR, m.get_scalar(SCALAR), SCALAR, unit="mV")
            write_userdata(stripped, local / f"case{i}.mat")
            vertices = np.asarray(m.vertices)
            projected = np.unique(cKDTree(vertices).query(m.measurement_positions())[1])
            distances = cKDTree(vertices[projected]).query(vertices)[0]
            savemat(local / f"case{i}_mask.mat", {"distance_mm": distances[:, None]})
    args.output.write_text(json.dumps(results, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    run()
