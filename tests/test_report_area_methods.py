"""Exercise report persistence and workbook calculations through the authenticated API."""

import time

import numpy as np
import pytest
from flask_jwt_extended import create_access_token
from sqlalchemy import JSON, create_engine
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Session

from pulse_ep.core import database
from pulse_ep.core.epmap import EPMap
from pulse_ep.core.models import (
    Base,
    ColormapModel,
    EPMapModel,
    MeasurementPointModel,
    ReportModel,
    StudyModel,
)
from pulse_ep.server import app as server

openpyxl = pytest.importorskip("openpyxl")


@pytest.fixture
def reports(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'reports.db'}")
    for table in Base.metadata.tables.values():
        for column in table.columns:
            if isinstance(column.type, (ARRAY, JSONB)):
                monkeypatch.setattr(column, "type", JSON())
    monkeypatch.setattr(database, "_Session", lambda: Session(engine))
    monkeypatch.setattr(server, "REPORTS_DIR", str(tmp_path))
    Base.metadata.create_all(engine)
    mesh = EPMap(
        map_name="Synthetic map",
        study_name="Report fixture",
        triangles=np.array([[0, 1, 2], [3, 4, 5]]),
        vertices=np.array(
            [[0, 0, 0], [20, 0, 0], [0, 10, 0], [30, 0, 0], [50, 0, 0], [30, 10, 0]], dtype=float
        ),
    )
    mesh.register_scalar(
        "voltage_bipolar", np.array([0.0, 0.0, 2.0, 1.0, 1.0, 1.0]), "voltage_bipolar"
    )
    with database.get_db_session() as session:
        study = StudyModel(name=mesh.study_name)
        session.add(study)
        session.flush()
        session.add(EPMapModel.from_epmap(mesh, study.id))
        session.add(ColormapModel("Report bins", ["#fff"] * 5, [0, 1, 2, 50, 100]))
    with server.app.app_context():
        token = create_access_token(identity="synthetic-writer", additional_claims={"role": "user"})
    try:
        yield server.app.test_client(), {"Authorization": f"Bearer {token}"}, tmp_path
    finally:
        engine.dispose()


def save_report(reports, **params):
    client, headers, _ = reports
    body = {"report_name": "Synthetic report", "map_ids": [1], "colormap_id": 1}
    return client.post("/save_report", json={**body, **params}, headers=headers)


@pytest.mark.parametrize(
    ("params", "method", "distance", "abs_low", "abs_high", "rel_high"),
    [
        ({}, "triangle_mean", 5, 1.0, 1.0, 1.0),
        ({"method": "openep"}, "openep", None, 1.0, 0.0, 0.0),
        ({"method": "piecewise_linear", "distance": 0}, "piecewise_linear", 0, 0.75, 1.25, 1.25),
        (
            {"method": "piecewise_linear", "distance": None},
            "piecewise_linear",
            None,
            0.75,
            1.25,
            1.25,
        ),
    ],
)
def test_saved_report_reuses_method_for_absolute_and_relative_areas(
    reports, params, method, distance, abs_low, abs_high, rel_high
):
    client, headers, path = reports
    assert save_report(reports, **params).status_code == 200
    (saved,) = client.get("/reports", headers=headers).get_json()
    assert saved["additional_data"]["method"] == method
    assert saved["additional_data"]["distance"] == distance
    with database.get_db_session() as session:
        # A later edit to the shared colour scale must not change this report.
        session.get(ColormapModel, 1).intervals = [0, 42, 100]
    server._build_report_excel(saved["id"])
    status = client.get(f"/reports/{saved['id']}/status", headers=headers).get_json()
    assert status["status"] == "ready", status
    assert client.get(f"/reports/{saved['id']}/download", headers=headers).status_code == 200
    wb = openpyxl.load_workbook(path / status["excel_file"], read_only=True, data_only=True)
    try:
        labels, data = list(wb.active.values)
        row = dict(zip(labels, data, strict=True))
        assert row["Total Area (cm²)"] == pytest.approx(2.0)
        assert row["0.0–1.0 (abs)"] == pytest.approx(abs_low)
        assert row["1.0–2.0 (abs)"] == pytest.approx(abs_high)
        assert row["50.0–100.0 (rel)"] == pytest.approx(rel_high)
        settings = list(wb["Analysis settings"].values)
        by_name = {r[0]: r[1] for r in settings}
        assert by_name["Area method"] == method
        assert by_name["Distance cutoff (mm)"] == ("Unmasked" if distance is None else distance)
        assert settings[-1][:4] == (1, "voltage_bipolar", "mV", False)
    finally:
        wb.close()


def test_legacy_report_reuses_legacy_settings_without_mutating_old_row(reports):
    client, headers, path = reports
    with database.get_db_session() as session:
        session.add(ReportModel([1], {"report_name": "Legacy", "colormap_id": 1}))
    (saved,) = client.get("/reports", headers=headers).get_json()
    assert saved["additional_data"] == {"method": "triangle_mean", "distance": 5.0}
    with database.get_db_session() as session:
        assert "method" not in session.get(ReportModel, saved["id"]).additional_data
    server._build_report_excel(saved["id"])
    status = client.get(f"/reports/{saved['id']}/status", headers=headers).get_json()
    assert status["status"] == "ready", status
    wb = openpyxl.load_workbook(path / status["excel_file"], read_only=True)
    try:
        assert "0.0–1.0 (abs)" in next(wb.active.values)
    finally:
        wb.close()


@pytest.mark.parametrize(
    "bad",
    [
        {"method": "linear"},
        {"method": None},
        {"method": []},
        {"distance": -1},
        {"distance": "nan"},
        {"distance": "inf"},
        {"distance": True},
    ],
)
def test_reject_invalid_report_areas_before_persisting(reports, bad):
    client, headers, _ = reports
    assert save_report(reports, **bad).status_code == 400
    assert client.get("/reports", headers=headers).get_json() == []


def generate_saved_report(reports, **params):
    client, headers, path = reports
    assert save_report(reports, **params).status_code == 200
    report = client.get("/reports", headers=headers).get_json()[-1]
    route = f"/reports/{report['id']}"
    assert client.post(f"{route}/generate", headers=headers).status_code == 202
    deadline = time.monotonic() + 10
    while True:
        status = client.get(f"{route}/status", headers=headers).get_json()
        if status["status"] != "generating" or time.monotonic() >= deadline:
            break
        time.sleep(0.02)
    assert status["status"] == "ready", status
    assert client.get(f"{route}/download", headers=headers).status_code == 200
    wb = openpyxl.load_workbook(path / status["excel_file"], read_only=True, data_only=True)
    try:
        labels, values = list(wb.active.values)
        return dict(zip(labels, values, strict=True)), list(wb["Analysis settings"].values)
    finally:
        wb.close()


def test_projected_measurements_distinguish_zero_distance_from_unmasked(reports):
    with database.get_db_session() as session:
        mesh = session.get(EPMapModel, 1)
        for index, vertex in enumerate(mesh.vertices[:3]):
            session.add(MeasurementPointModel(map_id=1, point_index=index, position=vertex))
    masked, settings = generate_saved_report(reports, method="piecewise_linear", distance=0)
    assert masked["1.0–2.0 (abs)"] == pytest.approx(0.25)
    assert settings[-1][3] is True
    unmasked, settings = generate_saved_report(reports, method="piecewise_linear", distance=None)
    assert unmasked["1.0–2.0 (abs)"] == pytest.approx(1.25)
    assert settings[-1][3] is False


def test_negative_activation_map_preserves_absolute_values_and_omits_relative_areas(reports):
    with database.get_db_session() as session:
        item = session.get(EPMapModel, 1)
        mesh = item.to_epmap()
        mesh.register_scalar(
            "activation_time", np.array([-3.0, -3.0, -1.0, -2.0, -2.0, -2.0]), "activation_time"
        )
        item.scalar_fields = {name: field.to_dict() for name, field in mesh.scalar_fields.items()}
        session.get(ColormapModel, 1).intervals = [-4, 0, 100]
    row, settings = generate_saved_report(
        reports, datatype="activation_time", method="piecewise_linear"
    )
    assert row["Min"] == -3
    assert row["Max"] == -1
    assert row["-4.0–0.0 (abs)"] == pytest.approx(2.0)
    assert row["0.0–100.0 (rel)"] is None
    assert settings[-1][1:3] == ("activation_time", "ms")


def test_excel_preserves_a_positive_band_below_four_decimal_places(reports):
    # A level near the upper vertex cuts off a similar triangle. In cm² its
    # area is ((2 - lower) / 2)² on the 1 cm² parent face.
    lower = 2.0 - 2.0**-10
    with database.get_db_session() as session:
        session.get(ColormapModel, 1).intervals = [lower, 2.0]
    row, _ = generate_saved_report(reports, method="piecewise_linear", distance=None)
    assert row[f"{lower}–2.0 (abs)"] == pytest.approx(2.0**-22, rel=1e-12, abs=0)
