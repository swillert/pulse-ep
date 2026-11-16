"""Compare the production OpenEP mode with analytical cases, source equations and archived MATLAB."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from clinical_area import SCALAR, load_clinical_maps
from scipy.spatial.distance import cdist

from pulse_ep import EPMap
from pulse_ep.core.importers.base import commit_plan, detect_vendor, prepare_plan
from pulse_ep.core.importers.source import source_for

TOLERANCE = 1e-10  # cm² for areas, mV for mean voltage
RADII = (None, 0, 2, 5, 10, 20, 1000)
BOUNDS = [(0.0, 0.5)]


def assert_match(actual, expected):
    np.testing.assert_allclose(actual, expected, atol=TOLERANCE, rtol=0)


def strict_area(epmap, radius=None):
    (area,) = epmap.calculate_areas_for_intervals(BOUNDS, SCALAR, distance=radius, method="openep")
    return float(area)


def archive_provenance(archive, reference):
    """Join the original result and input-summary tables without exporting their case labels."""
    with ZipFile(archive) as source:
        for path, expected_sha in reference["source_member_sha256"].items():
            assert sha256(source.read(path)).hexdigest() == expected_sha, path
        folder = "revision/evidence/openep-rest-050/"
        native = json.loads(source.read(folder + "matlab_results.json"))
        configurations = json.loads(source.read(folder + "config.json"))
        config_by_label = {row["label"]: row for row in configurations}
        metadata = json.loads(source.read(folder + "summary.json"))
    assert metadata["openep_commit"] == reference["openep_commit"]
    assert native["matlab"] == reference["matlab"]
    for row in reference["rows"]:
        result = native["results"][row["source_row_zero_based"]]
        config = config_by_label[result["label"]]
        assert result["passed"]
        assert [row[k] for k in ("vertices", "faces", "points")] == [
            config[k] for k in ("vertices", "triangles", "points")
        ]
        assert [row[k] for k in ("total_cm2", "openep_cm2", "mean_bipolar_mV")] == [
            result[k] for k in ("area_cm2", "low_voltage_area_cm2", "mean_bipolar_mV")
        ]


def analytical_cases():
    # The single right triangle has area 3 × 5 / 2 mm² = 0.075 cm².
    vertices = np.array([[0, 0, 0], [3, 0, 0], [0, 5, 0]], dtype=float)
    triangles = np.array([[0, 1, 2]])
    corner = [[-0.1, 0, 0]]  # Projected onto vertex 0 before applying the radius.
    nan = float("nan")
    cases = [
        ("interior", [0.2, 0.3, 0.4], None, None, 0.075),
        ("negative", [-0.25] * 3, None, None, 0),
        ("exact_lower", [0] * 3, None, None, 0),
        ("just_inside_lower", [0.000001] * 3, None, None, 0.075),
        ("just_inside_upper", [0.499999] * 3, None, None, 0.075),
        ("exact_upper", [0.5] * 3, None, None, 0),
        ("mixed_mean_on_upper", [0, 0.25, 1.25], None, None, 0),
        ("mixed_mean_inside", [0, 0.25, 1], None, None, 0.075),
        ("over_upper", [0.500001] * 3, None, None, 0),
        ("missing_one", [nan, 0.2, 0.3], None, None, 0),
        ("missing_two", [nan, nan, 0.3], None, None, 0),
        ("missing_all", [nan] * 3, None, None, 0),
        ("no_measurements_zero_radius", [0.25] * 3, None, 0, 0.075),
        ("one_projected_vertex_zero_radius", [0.25] * 3, corner, 0, 0),
        ("two_vertices_within_radius", [0.25] * 3, corner, 4.999, 0),
        ("third_vertex_exactly_at_5_mm", [0.25] * 3, corner, 5, 0.075),
        ("all_measured_zero_radius", [0.25] * 3, vertices, 0, 0.075),
    ]
    rows = []
    for name, voltage, points, radius, expected in cases:
        epmap = EPMap(
            name,
            "analytic",
            vertices=vertices,
            triangles=triangles,
            xyz=None if points is None else np.asarray(points),
        )
        epmap.register_scalar(SCALAR, np.array(voltage, dtype=float), SCALAR, unit="mV")
        area = strict_area(epmap, radius)
        assert_match(area, expected)
        rows.append(
            dict(
                case=name,
                radius_mm=radius,
                analytical_cm2=expected,
                production_cm2=area,
            )
        )
    return rows


def import_fixture(root, vendor):
    source = source_for(root / vendor / "synthetic_study")
    importer = detect_vendor(source)
    studies = commit_plan(importer, prepare_plan(importer, source), source)
    (epmap,) = [epmap for study in studies for epmap in study.epmaps]
    return epmap


def projected_distances(vertices, points):
    # Exhaustive search in blocks, independently of the production KD trees.
    projected = np.unique(
        np.concatenate(
            [
                cdist(block, vertices, "sqeuclidean").argmin(axis=1)
                for block in np.array_split(points, max(1, (len(points) + 255) // 256))
            ]
        )
    )
    return np.concatenate(
        [
            cdist(block, vertices[projected]).min(axis=1)
            for block in np.array_split(vertices, max(1, (len(vertices) + 255) // 256))
        ]
    )


def heron_areas(vertices, faces):
    corners = vertices[faces]
    lengths_sq = np.sum((corners - np.roll(corners, 1, axis=1)) ** 2, axis=2)
    radicand = np.sum(lengths_sq, axis=1) ** 2 - 2 * np.sum(lengths_sq**2, axis=1)
    if np.any(radicand < 0):
        raise ValueError("A face has negative squared area in the Heron reference.")
    return np.sqrt(radicand) / 400  # squared mm to cm²


def compare_map(name, epmap, native, is_clinical):
    vertices = np.asarray(epmap.vertices, dtype=float)
    faces = np.asarray(epmap.triangles)
    voltage = np.asarray(epmap.get_scalar(SCALAR))
    points = epmap.measurement_positions()
    assert (len(vertices), len(faces), len(points)) == (
        native["vertices"],
        native["faces"],
        native["points"],
    )
    face_area = heron_areas(vertices, faces)
    assert_match(face_area.sum(), native["total_cm2"])
    assert_match(np.nanmean(voltage), native["mean_bipolar_mV"])
    unmasked = strict_area(epmap)
    assert_match(unmasked, native["openep_cm2"])
    archived_row = dict(
        case=name,
        vertices=len(vertices),
        faces=len(faces),
        points=len(points),
        production_cm2=unmasked,
        archived_native_cm2=native["openep_cm2"],
        abs_error_cm2=abs(unmasked - native["openep_cm2"]),
    )
    if not is_clinical:
        return archived_row, []
    distances = projected_distances(vertices, points)
    rows = []
    for radius in RADII:
        field = voltage.copy()
        if radius is not None:
            field[distances > radius] = np.nan
        values = field[faces]
        face_mean = np.mean(values, axis=1)
        selected = (face_mean > 0) & (face_mean < 0.5)
        calculated = strict_area(epmap, radius)
        reference = float(face_area[selected].sum())
        assert_match(calculated, reference)
        finite_count = np.isfinite(values).sum(axis=1)
        rows.append(
            dict(
                case=name,
                radius_mm=radius,
                finite_vertices=int(np.isfinite(field).sum()),
                partial_faces=int(np.isin(finite_count, [1, 2]).sum()),
                selected_faces=int(selected.sum()),
                production_cm2=calculated,
                independent_heron_cm2=reference,
                abs_error_cm2=abs(calculated - reference),
            )
        )
    return archived_row, rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixtures", type=Path, help="tests/fixtures/synthetic in the software tree")
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--clinical",
        type=Path,
        help="Local CARTO export containing the two manuscript maps",
    )
    parser.add_argument(
        "--verify-archive", type=Path, help="Optional original submission supps.zip"
    )
    args = parser.parse_args()
    reference = json.loads(Path(__file__).with_name("openep_archived_native.json").read_text())
    if args.verify_archive:
        archive_provenance(args.verify_archive, reference)
    maps = {
        f"synthetic_{vendor}": import_fixture(args.fixtures, vendor)
        for vendor in ("carto", "ensite")
    }
    if args.clinical:
        maps.update(
            {f"clinical_carto_{len(m.vertices)}": m for m in load_clinical_maps(args.clinical)}
        )
    expected = {row["case"]: row for row in reference["rows"]}
    native, masked = [], []
    for name, epmap in maps.items():
        archived_row, more_rows = compare_map(
            name, epmap, expected[name], name.startswith("clinical")
        )
        native.append(archived_row)
        masked.extend(more_rows)
    output = dict(
        absolute_tolerance_cm2=TOLERANCE,
        analytical=analytical_cases(),
        archived_native_comparisons=native,
        independent_clinical_comparisons=masked,
    )
    args.output.write_text(json.dumps(output, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
