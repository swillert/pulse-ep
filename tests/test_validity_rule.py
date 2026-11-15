"""A vertex the vendor marks invalid is missing for every computation.

EnSite X writes a value at every vertex of a surface and says in
``<Map_status>`` which of them carry a measurement: ``0=good, 1=scar
(lowV_id), 2=unsampled (beyond InterpDist)``. Until 0.7.0 only the OpenEP
export looked at that; the area calculation and the scalar listing counted
every finite number, so the same map gave one low-voltage area over REST and
another from its own OpenEP file.

Everything here is synthetic: a flat 2 mm grid written as a DIF file, with all
three status codes (no clinical export seen so far contains code 1). The
expected areas are computed in this file from the generated arrays, by rules
written out below, and never from pulse-ep's own area code.
"""

from __future__ import annotations

import numpy as np
import pytest
from flask_jwt_extended import create_access_token
from sqlalchemy import JSON, create_engine
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Session

from pulse_ep.core import database
from pulse_ep.core.comparison import compare_maps
from pulse_ep.core.epmap import EPMap
from pulse_ep.core.importers.carto import register_carto_scalars
from pulse_ep.core.importers.ensite import (
    DIF_STATUS_VALID,
    dif_status_valid,
    dif_to_epmap,
    parse_dif,
    parse_map_descriptor,
)
from pulse_ep.core.measurement import MeasurementPoint
from pulse_ep.core.models import Base, ColormapModel, EPMapModel, persist_study
from pulse_ep.core.openep import write_userdata_payload
from pulse_ep.core.openep_io import stored_userdata
from pulse_ep.core.scalar_field import ScalarField, valid_values
from pulse_ep.core.study import Study
from pulse_ep.mcp.anonymize import Anonymiser
from pulse_ep.mcp.client import PulseEpClient
from pulse_ep.mcp.tools import Tools
from pulse_ep.server import app as server

INTERVALS = [(0.0, 0.5), (0.5, 1.5), (1.5, 100.0)]
METHODS = ("triangle_mean", "openep", "piecewise_linear")
N = 13  # vertices per side
SPACING = 2.0  # mm


# --- the synthetic surface -------------------------------------------------


def _surface():
    """Vertices, triangles, values and status codes of the test surface.

    Left of x = 12 mm the vertices are sampled (status 0) with a voltage that
    rises from 0.1 to about 2.1 mV. Three of them in the low-voltage corner
    carry status 1 (scar). Right of it every vertex is unsampled (status 2)
    and holds 3 mV — a number, as in a real export, and one that would add
    its whole area to the band above 1.5 mV.
    """
    ix, iy = np.meshgrid(np.arange(N), np.arange(N), indexing="ij")
    vertices = np.column_stack(
        [ix.ravel() * SPACING, iy.ravel() * SPACING, np.zeros(N * N)]
    ).astype(float)
    quads = [
        (i * N + j, (i + 1) * N + j, (i + 1) * N + j + 1, i * N + j + 1)
        for i in range(N - 1)
        for j in range(N - 1)
    ]
    triangles = np.array([t for a, b, c, d in quads for t in ((a, b, c), (a, c, d))])
    x, y = vertices[:, 0], vertices[:, 1]
    # No vertex value and no face mean lands on a threshold (checked below).
    values = 0.1 + 0.083 * x + 0.0417 * y + 0.0031 * np.sin(1.7 * x + 0.9 * y)
    status = np.zeros(N * N, dtype=int)
    status[x > 12.0] = 2
    values[status == 2] = 3.0
    status[(x <= 2.0) & (y <= 2.0) & (x + y > 0)] = 1
    return vertices, triangles, values, status


def _dif_xml(vertices, triangles, values, status) -> bytes:
    def text(array, fmt):
        return " ".join(fmt % v for v in np.asarray(array).ravel())

    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<DIF><DIFHeader><Version>SJM_DIF_5.0</Version></DIFHeader>"
        "<DIFBody><Volumes number='1'><Volume name='Surface'>"
        f"<Vertices number='{len(vertices)}'>{text(vertices, '%.6f')}</Vertices>"
        f"<Polygons number='{len(triangles)}'>{text(triangles + 1, '%d')}</Polygons>"
        "<!-- Data values at each vertex of DxL map P-P Voltage (bi) -->"
        f"<Map_data number='{len(values)}'>{text(values, '%.17g')}</Map_data>"
        "<!-- Map_status for each vertex: 0=good, 1=scar (lowV_id), "
        "2=unsampled (beyond InterpDist) -->"
        f"<Map_status number='{len(status)}'>{text(status, '%d')}</Map_status>"
        "</Volume></Volumes></DIFBody></DIF>"
    ).encode()


def _imported(with_points: bool = False) -> EPMap:
    vertices, triangles, values, status = _surface()
    (volume,) = parse_dif(_dif_xml(vertices, triangles, values, status))
    epmap = dif_to_epmap(
        volume, parse_map_descriptor("Contact_Mapping_Model.xml"), "Validity", "ensite/test"
    )
    if with_points:
        epmap.measurement_points = [
            MeasurementPoint(position=p, source_id=str(i)) for i, p in enumerate(_positions())
        ]
    return epmap


def _positions() -> np.ndarray:
    """Three acquisition sites: two among sampled vertices, one on the border
    of the unsampled part, so the 5 mm neighbourhood holds vertices of every
    status code."""
    return np.array([[2.2, 1.9, 0.4], [8.1, 15.8, -0.3], [12.3, 6.1, 0.2]])


# --- the independent calculation -------------------------------------------


def _face_areas_cm2(vertices, triangles):
    a, b, c = (vertices[triangles[:, k]] for k in range(3))
    return 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1) / 100.0


def _clip(polygon, bound, keep_above):
    """Sutherland–Hodgman on (x, y, z, f) corners against f >= bound or f <= bound."""
    out = []
    for k, p in enumerate(polygon):
        q = polygon[(k + 1) % len(polygon)]
        p_in = p[3] >= bound if keep_above else p[3] <= bound
        q_in = q[3] >= bound if keep_above else q[3] <= bound
        if p_in:
            out.append(p)
        if p_in != q_in:
            t = (bound - p[3]) / (q[3] - p[3])
            out.append(p + t * (q - p))
    return out


def _polygon_area_cm2(polygon):
    if len(polygon) < 3:
        return 0.0
    xyz = np.array([p[:3] for p in polygon])
    total = np.zeros(3)
    for k in range(1, len(xyz) - 1):
        total += np.cross(xyz[k] - xyz[0], xyz[k + 1] - xyz[0])
    return 0.5 * float(np.linalg.norm(total)) / 100.0


def _reference_areas(vertices, triangles, usable, method):
    """Interval areas from per-vertex values in which NaN means missing.

    ``triangle_mean``: a face with at least one value belongs to the band that
    holds the mean of its values, lower bound included, upper bound excluded
    except in the last band. ``openep``: a face with three values belongs to
    the band strictly containing their mean. ``piecewise_linear``: a face with
    three values is cut along the lines where the linearly interpolated value
    equals a bound.
    """
    face_values = usable[triangles]
    areas = _face_areas_cm2(vertices, triangles)
    complete = np.isfinite(face_values).all(axis=1)
    last = INTERVALS[-1][1]
    result = []
    for lo, hi in INTERVALS:
        if method == "triangle_mean":
            some = np.isfinite(face_values).any(axis=1)
            mean = np.full(len(triangles), np.nan)
            mean[some] = np.nanmean(face_values[some], axis=1)
            inside = (mean >= lo) & ((mean <= hi) if hi == last else (mean < hi))
            result.append(float(areas[inside].sum()))
        elif method == "openep":
            mean = face_values[complete].mean(axis=1)
            result.append(float(areas[complete][(lo < mean) & (mean < hi)].sum()))
        else:
            total = 0.0
            for face in np.flatnonzero(complete):
                corners = [np.append(vertices[v], usable[v]).astype(float) for v in triangles[face]]
                total += _polygon_area_cm2(_clip(_clip(corners, lo, True), hi, False))
            result.append(total)
    return result


def _within(vertices, positions, distance):
    """Vertices no farther than ``distance`` from the vertex nearest to a site."""
    gaps = np.linalg.norm(vertices[None, :, :] - positions[:, None, :], axis=2)
    projected = vertices[gaps.argmin(axis=1)]
    return (
        np.linalg.norm(vertices[:, None, :] - projected[None, :, :], axis=2).min(axis=1) <= distance
    )


def _usable(values, status):
    return np.where(np.isin(status, (0, 1)), values, np.nan)


# --- the rule itself -------------------------------------------------------


def test_status_codes_zero_and_one_are_valid_and_nothing_else_is():
    assert DIF_STATUS_VALID == (0, 1)
    np.testing.assert_array_equal(
        dif_status_valid(np.array([0.0, 1.0, 2.0, 3.0, -1.0, np.nan])),
        [True, True, False, False, False, False],
    )


def test_a_scar_vertex_is_a_valid_low_voltage_vertex_after_import():
    vertices, triangles, values, status = _surface()
    assert set(np.unique(status)) == {0, 1, 2}
    (volume,) = parse_dif(_dif_xml(vertices, triangles, values, status))
    np.testing.assert_array_equal(volume.status_mask, status != 2)
    assert volume.status_mask[status == 1].all()
    assert (values[status == 1] < 0.5).all()


def test_valid_values_blanks_masked_vertices_and_leaves_the_stored_array_alone():
    stored = np.array([0.2, 3.0, 0.4])
    field = ScalarField(stored, "voltage_bipolar", status_mask=np.array([True, False, True]))
    np.testing.assert_array_equal(field.valid_values(), [0.2, np.nan, 0.4])
    np.testing.assert_array_equal(field.values, [0.2, 3.0, 0.4])
    assert field.values is stored


def test_a_field_without_a_mask_is_returned_as_stored():
    stored = np.array([0.2, np.nan, 0.4])
    assert valid_values(stored) is stored
    assert ScalarField(stored, "voltage_bipolar").valid_values() is stored


def test_a_mask_of_the_wrong_length_is_refused_rather_than_guessed():
    with pytest.raises(ValueError, match="2 entries for 3 values"):
        valid_values([0.1, 0.2, 0.3], [True, False])


def test_carto_fields_carry_no_status_and_are_unchanged():
    """CARTO marks a vertex without a datum by a sentinel value, which its
    reader turns into NaN at import; there is no status array to apply."""
    m = EPMap("carto", "s", vertices=np.zeros((3, 3)), triangles=np.array([[0, 1, 2]]))
    register_carto_scalars(m, np.column_stack([[10.0, np.nan, 30.0], [0.2, 0.4, np.nan]]))
    for name in ("activation_time", "voltage_bipolar"):
        field = m.scalar_fields[name]
        assert field.status_mask is None
        assert m.get_scalar(name) is field.values


# --- areas -----------------------------------------------------------------


def test_the_surface_separates_the_rules():
    """Guard for the fixture: no value on a threshold, and the three status
    groups each change an area, so a test below cannot pass by coincidence."""
    vertices, triangles, values, status = _surface()
    bounds = [0.5, 1.5]
    assert not np.isin(values, bounds).any()
    assert not np.isin(_usable(values, status)[triangles].mean(axis=1), bounds).any()
    for method in METHODS:
        ignored = _reference_areas(vertices, triangles, values, method)
        only_good = _reference_areas(
            vertices, triangles, np.where(status == 0, values, np.nan), method
        )
        expected = _reference_areas(vertices, triangles, _usable(values, status), method)
        assert ignored[2] - expected[2] > 1.0  # unsampled vertices hold 3 mV
        assert expected[0] - only_good[0] > 0.01  # scar vertices are low voltage


@pytest.mark.parametrize("method", METHODS)
def test_areas_equal_the_independent_calculation_on_status_zero_or_one(method):
    vertices, triangles, values, status = _surface()
    expected = _reference_areas(vertices, triangles, _usable(values, status), method)
    served = _imported().calculate_areas_for_intervals(INTERVALS, method=method)
    assert served == pytest.approx(expected, abs=1e-12)
    # … and not the area of every finite number, which is what 0.6.0 returned.
    ignored = _reference_areas(vertices, triangles, values, method)
    assert abs(served[2] - ignored[2]) > 1.0


@pytest.mark.parametrize("method", METHODS)
def test_distance_mask_and_status_apply_together(method):
    vertices, triangles, values, status = _surface()
    near = _within(vertices, _positions(), 5.0)
    assert {int(code) for code in status[near]} == {0, 1, 2}
    usable = np.where(near, _usable(values, status), np.nan)
    expected = _reference_areas(vertices, triangles, usable, method)
    served = _imported(with_points=True).calculate_areas_for_intervals(
        INTERVALS, distance=5.0, method=method
    )
    assert served == pytest.approx(expected, abs=1e-12)
    without_status = _reference_areas(vertices, triangles, np.where(near, values, np.nan), method)
    assert abs(served[2] - without_status[2]) > 0.05


def test_statistics_after_an_area_call_are_those_of_valid_vertices():
    _, _, values, status = _surface()
    m = _imported()
    m.calculate_areas_for_intervals(INTERVALS, method="openep")
    low, high, mean, _ = m.get_scalar_statistics("voltage_bipolar")
    valid = values[status != 2]
    assert (low, high) == (valid.min(), valid.max())
    assert mean == pytest.approx(valid.mean())
    assert high < 3.0


def test_the_display_mesh_shows_invalid_vertices_as_missing():
    m = EPMap("one face", "s", vertices=np.eye(3) * 10, triangles=np.array([[0, 1, 2]]))
    m.register_scalar(
        "voltage_bipolar",
        np.array([0.2, 3.0, 0.4]),
        "voltage_bipolar",
        status_mask=np.array([True, False, True]),
    )
    shown = m.extract_mesh_data("voltage_bipolar")["mesh_data"]["scalar_data"]
    np.testing.assert_array_equal(shown, [0.2, np.nan, 0.4])


def test_comparison_has_no_delta_where_either_map_is_invalid():
    def flat(values, mask):
        m = EPMap("m", "s", vertices=np.eye(3) * 10, triangles=np.array([[0, 1, 2]]))
        m.register_scalar("voltage_bipolar", np.array(values), "voltage_bipolar", status_mask=mask)
        return m

    a = flat([1.0, 2.0, 3.0], np.array([True, False, True]))
    b = flat([0.5, 0.5, 0.5], np.array([True, True, False]))
    result = compare_maps(a, b, "voltage_bipolar")
    np.testing.assert_array_equal(result.delta, [0.5, np.nan, np.nan])


# --- stored maps, REST, MCP, OpenEP ----------------------------------------

EXPORTED, NO_POINTS, EARLIER, NO_MASK = 1, 2, 3, 4


@pytest.fixture
def service(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'validity.db'}")
    for table in Base.metadata.tables.values():
        for column in table.columns:
            if isinstance(column.type, (ARRAY, JSONB)):
                monkeypatch.setattr(column, "type", JSON())
    monkeypatch.setattr(database, "_Session", lambda: Session(engine))
    monkeypatch.setattr(server, "REPORTS_DIR", str(tmp_path))
    Base.metadata.create_all(engine)

    with_points = _imported(with_points=True)
    without_points = _imported()
    without_points.map_name = "no points"
    with database.get_db_session() as session:
        persist_study(session, Study("Validity", [with_points, without_points]))
        session.add(ColormapModel("bands", ["#fff"] * 4, [0.0, 0.5, 1.5, 100.0]))
        study_id = session.query(EPMapModel).first().study_id
        # 3: a row as 0.6.0 wrote it — the same JSON keys, the mask made from
        # "status == 0", so the scar vertices are false in it.
        # 4: a row whose field has no mask at all.
        vertices, triangles, values, status = _surface()
        for name, mask in (("stored by 0.6.0", (status == 0).tolist()), ("no mask", None)):
            session.add(
                EPMapModel(
                    study_id=study_id,
                    study_name="Validity",
                    map_name=name,
                    vertices=vertices.tolist(),
                    triangles=triangles.tolist(),
                    scalar_fields={
                        "voltage_bipolar": {
                            "values": values.tolist(),
                            "kind": "voltage_bipolar",
                            "unit": "mV",
                            "status_mask": mask,
                            "source": "ensite/test",
                        }
                    },
                )
            )
    with server.app.app_context():
        token = create_access_token(identity="reader", additional_claims={"role": "user"})
    client = server.app.test_client()
    headers = {"Authorization": f"Bearer {token}"}

    def call(path, body=None):
        if body is None:
            return client.get(path, headers=headers)
        return client.post(path, json=body, headers=headers)

    try:
        with database.get_db_session() as session:
            ids = [m.id for m in session.query(EPMapModel).order_by(EPMapModel.id)]
        assert ids == [EXPORTED, NO_POINTS, EARLIER, NO_MASK]
        yield call
    finally:
        engine.dispose()


def _rest_areas(service, map_id, method, distance=None):
    reply = service(
        "/calculate_areas_for_intervals",
        {"map_id": map_id, "intervals": INTERVALS, "method": method, "distance": distance},
    )
    assert reply.status_code == 200, reply.get_json()
    return reply.get_json()["areas"]


def _listed(service, map_id):
    reply = service(f"/epmaps/{map_id}/scalars")
    assert reply.status_code == 200
    (entry,) = reply.get_json()["scalars"]
    return entry


def test_scalar_listing_counts_and_ranges_valid_vertices_only(service):
    _, _, values, status = _surface()
    valid = values[status != 2]
    entry = _listed(service, EXPORTED)
    assert entry["n_valid"] == int(np.isin(status, (0, 1)).sum()) == len(valid)
    assert entry["n_status_invalid"] == int((status == 2).sum())
    assert entry["n_valid"] + entry["n_status_invalid"] == len(values)
    assert (entry["min"], entry["max"]) == (valid.min(), valid.max())
    assert entry["max"] < 3.0  # the number the unsampled vertices carry


def test_scalar_listing_of_a_field_without_a_mask_is_as_before(service):
    _, _, values, _ = _surface()
    entry = _listed(service, NO_MASK)
    assert (entry["n_valid"], entry["n_status_invalid"]) == (len(values), None)
    assert entry["max"] == 3.0


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("distance", [None, 5.0])
def test_rest_areas_equal_the_independent_calculation(service, method, distance):
    vertices, triangles, values, status = _surface()
    usable = _usable(values, status)
    if distance is not None:
        usable = np.where(_within(vertices, _positions(), distance), usable, np.nan)
    expected = _reference_areas(vertices, triangles, usable, method)
    assert _rest_areas(service, EXPORTED, method, distance) == pytest.approx(expected, abs=1e-12)


@pytest.mark.parametrize("method", METHODS)
def test_rest_area_equals_the_area_read_from_the_openep_export(service, method, tmp_path):
    """The inconsistency this rule removes: the OpenEP file blanked unsampled
    vertices, the service counted them."""
    from scipy.io import loadmat

    with database.get_db_session() as session:
        userdata = stored_userdata(session, session.get(EPMapModel, NO_POINTS))
    path = tmp_path / "map.mat"
    write_userdata_payload(userdata, str(path))  # what pulse-ep-export-openep writes
    surface = loadmat(str(path), squeeze_me=True, struct_as_record=False)["userdata"].surface
    vertices = np.asarray(surface.triRep.X, dtype=float)
    triangles = np.asarray(surface.triRep.Triangulation, dtype=int) - 1  # MATLAB is 1-based
    bipolar = np.asarray(surface.act_bip, dtype=float)[:, 1]

    _, _, values, status = _surface()
    np.testing.assert_array_equal(np.isfinite(bipolar), np.isin(status, (0, 1)))
    from_file = _reference_areas(vertices, triangles, bipolar, method)
    assert _rest_areas(service, NO_POINTS, method) == pytest.approx(from_file, abs=1e-12)


def test_report_workbook_holds_areas_and_statistics_of_valid_vertices(service, tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    vertices, triangles, values, status = _surface()
    saved = service(
        "/save_report",
        {
            "report_name": "validity",
            "map_ids": [NO_POINTS],
            "colormap_id": 1,
            "method": "openep",
            "distance": None,
        },
    )
    assert saved.status_code == 200, saved.get_json()
    (report,) = service("/reports").get_json()
    server._build_report_excel(report["id"])
    state = service(f"/reports/{report['id']}/status").get_json()
    assert state["status"] == "ready", state
    workbook = openpyxl.load_workbook(
        tmp_path / state["excel_file"], read_only=True, data_only=True
    )
    try:
        labels, data = list(workbook.active.values)
    finally:
        workbook.close()
    row = dict(zip(labels, data, strict=True))
    expected = _reference_areas(vertices, triangles, _usable(values, status), "openep")
    for label, area in zip(
        ("0.0–0.5 (abs)", "0.5–1.5 (abs)", "1.5–100.0 (abs)"), expected, strict=True
    ):
        assert row[label] == pytest.approx(area, abs=1e-12)
    valid = values[status != 2]
    # the workbook keeps 15 significant digits
    assert (row["Min"], row["Max"]) == pytest.approx((valid.min(), valid.max()), rel=1e-14)
    assert row["Mean"] == pytest.approx(valid.mean())
    assert row["Max"] < 3.0  # the number the unsampled vertices carry


def test_raw_export_keeps_the_values_as_exported_and_the_status(service):
    _, _, values, status = _surface()
    reply = service(f"/get_mesh_data?map_id={EXPORTED}&representation=raw").get_json()
    assert reply["processing"]["status_mask_applied"] is False
    np.testing.assert_array_equal(reply["mesh_data"]["scalar_data"], values)
    field = reply["mesh_data"]["scalar_fields"]["voltage_bipolar"]
    np.testing.assert_array_equal(field["values"], values)
    np.testing.assert_array_equal(field["status_mask"], status != 2)
    assert np.asarray(reply["mesh_data"]["scalar_data"])[status == 2].tolist() == [3.0] * int(
        (status == 2).sum()
    )


@pytest.mark.parametrize("method", METHODS)
def test_a_map_stored_by_an_earlier_version_is_masked_without_reimport(service, method):
    """Its mask is in the database already. Unsampled vertices are excluded at
    once; the scar vertices stay excluded until the export is imported again,
    because the stored mask no longer says which false entry was which code."""
    vertices, triangles, values, status = _surface()
    only_good = _reference_areas(vertices, triangles, np.where(status == 0, values, np.nan), method)
    assert _rest_areas(service, EARLIER, method) == pytest.approx(only_good, abs=1e-12)
    assert _listed(service, EARLIER)["n_valid"] == int((status == 0).sum())


@pytest.mark.parametrize("method", METHODS)
def test_a_stored_field_without_a_mask_counts_every_finite_value(service, method):
    vertices, triangles, values, _ = _surface()
    expected = _reference_areas(vertices, triangles, values, method)
    assert _rest_areas(service, NO_MASK, method) == pytest.approx(expected, abs=1e-12)


def test_mcp_reports_the_same_counts_and_area(service, monkeypatch):
    """The MCP tools are a REST client: they inherit the rule, and say so."""
    client = PulseEpClient()
    monkeypatch.setattr(client, "get_json", lambda path, params=None: service(path).get_json())
    monkeypatch.setattr(client, "post_json", lambda path, body: service(path, body).get_json())
    tools = Tools(client, Anonymiser())
    vertices, triangles, values, status = _surface()
    (entry,) = tools.map_summary(NO_POINTS)["scalars"]
    assert entry["n_valid"] == int((status != 2).sum())
    assert entry["n_status_invalid"] == int((status == 2).sum())
    expected = _reference_areas(vertices, triangles, _usable(values, status), "openep")
    result = tools.area_of_range(NO_POINTS, 1.5, 100.0, method="openep")
    assert result["area"] == pytest.approx(expected[2], abs=1e-12)
