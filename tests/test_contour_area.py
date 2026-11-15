import importlib

import numpy as np
import pytest
from flask_jwt_extended import create_access_token

from pulse_ep import EPMap
from pulse_ep.core.comparison import geometry_distances


def triangle(values, dtype=float):
    vertices = np.array([[0, 0, 0], [10, 0, 0], [0, 10, 0]], dtype=float)
    m = EPMap("triangle", "test", vertices=vertices, triangles=np.array([[0, 1, 2]]))
    m.register_scalar(
        "voltage_bipolar", np.asarray(values, dtype=dtype), "voltage_bipolar", unit="mV"
    )
    return m


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ([0, 1, 1], [0.125, 0.375]),
        ([0, 0, 1], [0.375, 0.125]),
        ([0, 0.5, 1], [0.25, 0.25]),
        ([0.5, 0.5, 0.5], [0, 0.5]),
        ([1, 1, 1], [0, 0.5]),
        ([np.nan, 0, 1], [0, 0]),
    ],
)
def test_interpolated_partition(values, expected):
    m = triangle(values)
    areas = m.calculate_areas_for_intervals([(0, 0.5), (0.5, 1)], method="piecewise_linear")
    assert areas == pytest.approx(expected)


@pytest.mark.parametrize("dtype", [np.float32, np.float64])
@pytest.mark.parametrize(
    ("values", "lo", "hi", "fraction"),
    [
        ([0, 0, 1], 1 - 2**-29, 1 - 2**-30, 3 * 2**-60),
        ([0, 1, 1], 0.75 - 2**-53, 0.75, 2**-53 * (1.5 - 2**-53)),
    ],
)
def test_contour_resolves_narrow_bands_on_both_density_branches(values, lo, hi, fraction, dtype):
    # Each exact fraction integrates 2(1-x) or 2x on a 0.5 cm² triangle.
    (area,) = triangle(values, dtype).calculate_areas_for_intervals(
        [(lo, hi)], method="piecewise_linear"
    )
    assert area == pytest.approx(0.5 * fraction, rel=4e-15, abs=0)


@pytest.mark.parametrize(
    ("faces", "whole_area"),
    [([[0, 1, 2], [0, 2, 3]], 0), ([[0, 1, 3], [1, 2, 3]], 0.5)],
)
def test_affine_contour_area_is_invariant_to_the_square_diagonal(faces, whole_area):
    vertices = np.array([[0, 0, 0], [10, 0, 0], [10, 10, 0], [0, 10, 0]], dtype=float)
    voltage = (vertices[:, 0] + 2 * vertices[:, 1]) / 10
    m = EPMap("square", "test", vertices=vertices, triangles=np.array(faces))
    m.register_scalar("voltage_bipolar", voltage, "voltage_bipolar", unit="mV")
    # The upper contour y = (12 - x)/2 cuts off 35 mm² on either triangulation.
    interval = [(0, 1.2)]
    contour = m.calculate_areas_for_intervals(interval, method="piecewise_linear")
    whole = m.calculate_areas_for_intervals(interval, method="openep")
    assert contour == pytest.approx([0.35])
    assert whole == pytest.approx([whole_area])


def test_mask_and_partial_faces_depend_on_area_method():
    m = triangle([0, 1, 1])
    m.xyz = m.vertices[:1]
    assert m.calculate_areas_for_intervals([(0, 1)], distance=None) == pytest.approx([0.5])
    assert m.calculate_areas_for_intervals([(0, 1)], distance=0) == pytest.approx([0.5])
    assert m.calculate_areas_for_intervals([(0, 1)], distance=0, method="piecewise_linear") == [0]


def test_rest_contour_method_and_invalid_method(monkeypatch):
    module = importlib.import_module("pulse_ep.server.app")
    monkeypatch.setattr(module, "get_epmap_from_db", lambda _: triangle([0, 1, 1]))
    monkeypatch.setitem(module.app.config, "JWT_SECRET_KEY", "contour-test-secret-key-" * 3)
    with module.app.app_context():
        headers = {"Authorization": "Bearer " + create_access_token(identity="tester")}
    payload = {"map_id": 1, "intervals": [[0, 0.5]], "method": "piecewise_linear"}
    client = module.app.test_client()
    resp = client.post("/calculate_areas_for_intervals", json=payload, headers=headers)
    assert resp.status_code == 200
    assert resp.get_json()["areas"] == pytest.approx([0.125])
    payload["method"] = "wrong"
    assert (
        client.post("/calculate_areas_for_intervals", json=payload, headers=headers).status_code
        == 400
    )


def test_geometry_qc_reports_both_directions_for_different_sampling():
    a, b = triangle([0, 1, 1]), triangle([0, 1, 1])
    b.vertices = b.vertices[:1]
    qc = geometry_distances(a, b)
    assert qc["a_to_b"]["max_mm"] == pytest.approx(10)
    assert qc["b_to_a"]["max_mm"] == pytest.approx(0)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (-1, [0, 0, 0]),
        (-0.5, [0.5, 0, 0]),
        (0, [0, 0, 0]),
        (0.25, [0, 0.5, 0]),
        (0.5, [0, 0, 0]),
        (1.0, [0, 0, 0]),
    ],
)
def test_openep_keeps_both_edges_of_each_interval_open(value, expected):
    m = triangle([value] * 3)
    assert m.calculate_areas_for_intervals(
        [(-1, 0), (0, 0.5), (0.5, 1)], method="openep"
    ) == pytest.approx(expected)


def test_openep_uses_complete_triangle_mean_and_applies_support_mask_first():
    m = triangle([-1, 0.75, 1])
    intervals = [(0, 0.5), (0.25, 0.25), (0, 2)]
    assert m.calculate_areas_for_intervals(intervals, method="openep") == pytest.approx(
        [0.5, 0, 0.5]
    )
    m.xyz = m.vertices[:1]
    assert m.calculate_areas_for_intervals(intervals, distance=0, method="openep") == [0, 0, 0]
    assert m.calculate_areas_for_intervals(
        intervals, distance=None, method="openep"
    ) == pytest.approx([0.5, 0, 0.5])
    m = triangle([np.nan, -0.25, -0.25])
    assert m.calculate_areas_for_intervals([(-1, 0)], method="openep") == [0]
    assert m.calculate_areas_for_intervals([(-1, 0)]) == pytest.approx([0.5])


def test_extreme_finite_span_and_single_precision_areas():
    from pulse_ep.core.surface_area import linear_interval_areas, openep_interval_areas

    extreme = np.array([[-1e308, 0.0, 1e308]])
    with np.errstate(over="raise", invalid="raise"):
        assert linear_interval_areas(extreme, [100], [(-1e308, 0.0)]) == [0.5]

    # A float32 reduction can lose increments smaller than one large face's ulp.
    area = np.array([2**28, 1, 1, 1], dtype=np.float32)
    full = np.ones((len(area), 3), dtype=np.float32)
    expected = (2**28 + 3) / 100.0
    assert openep_interval_areas(full, area, [(0, 2)]) == [expected]
    assert linear_interval_areas(full, area, [(0, 2)]) == pytest.approx([expected], abs=1e-9, rel=0)


def test_both_face_rules_accept_plain_sequences():
    # linear_interval_areas coerced its input; openep_interval_areas indexed a list
    # with a boolean array and raised TypeError.
    from pulse_ep.core.surface_area import linear_interval_areas, openep_interval_areas

    faces = [[0, 1, 2], [float("nan"), 1, 1], [0.5, 0.5, 0.5]]
    areas = [100, 100, 100]
    # Face means are 1 and 0.5: both lie inside (0, 2), neither strictly inside (0.5, 1).
    assert openep_interval_areas(faces, areas, [(0, 2), (0.5, 1)]) == [2.0, 0.0]
    # F(t) = t^2 / 2 on the first face gives 0.5 - 0.125; the constant face adds 1.
    assert linear_interval_areas(faces, areas, [(0, 2), (0.5, 1)]) == pytest.approx([2.0, 1.375])


def test_display_mesh_and_masks_preserve_source_fields_for_later_analysis():
    import pyvista as pv
    from scipy.spatial import cKDTree

    surface = pv.Sphere(theta_resolution=14, phi_resolution=12).triangulate()
    values = np.arange(surface.n_points, dtype=float) / surface.n_points
    m = EPMap(
        "sphere",
        "tests",
        vertices=surface.points.copy(),
        triangles=surface.faces.reshape(-1, 4)[:, 1:].copy(),
        xyz=surface.points[:1].copy(),
        act_bip=np.column_stack([values, values]),
    )
    m.register_scalar(
        "voltage_bipolar", values.copy(), "voltage_bipolar", status_mask=(values < 0.5)
    )
    intervals = [(0, 0.5), (0.5, 1)]
    expected = m.calculate_areas_for_intervals(intervals, method="piecewise_linear")
    rendered = m.extract_mesh_data("voltage_bipolar", distance=0)
    display = rendered["mesh_data"]["vertices"]
    assert len(display) < len(values)
    assert np.isnan(rendered["mesh_data"]["scalar_data"]).any()
    nearest = cKDTree(m.vertices).query(display)[1]
    # What an analysis reads: the stored values with the vendor-invalid vertices
    # missing. Rendering with a distance mask must not change that view, nor the
    # stored numbers behind it.
    usable = np.where(values < 0.5, values, np.nan)
    _, unmasked = m.interpolate_scalar_values(m.get_scalar("voltage_bipolar"), "voltage_bipolar")
    np.testing.assert_array_equal(unmasked, usable[nearest])
    np.testing.assert_array_equal(m.get_scalar("voltage_bipolar"), usable)
    np.testing.assert_array_equal(m.scalar_fields["voltage_bipolar"].values, values)
    np.testing.assert_array_equal(m.act_bip, np.column_stack([values, values]))
    np.testing.assert_array_equal(m.scalar_fields["voltage_bipolar"].status_mask, values < 0.5)
    assert m.calculate_areas_for_intervals(intervals, method="piecewise_linear") == expected


def test_single_open_face_can_be_rendered_with_and_without_measurements():
    m = triangle([0, 1, 2])
    for positions in (None, m.vertices[:1]):
        m.xyz = positions
        result = m.extract_mesh_data("voltage_bipolar", distance=None)
        np.testing.assert_array_equal(result["mesh_data"]["faces"], m.triangles)
        np.testing.assert_array_equal(result["mesh_data"]["scalar_data"], [0, 1, 2])
        assert len(result["point_data"]["coordinates"]) == int(positions is not None)
