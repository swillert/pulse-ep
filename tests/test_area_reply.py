"""What an area reply says about itself, and what counts as a distance.

Through the authenticated endpoints on stored maps (SQLite stand-in for the
JSONB/ARRAY columns, as in ``test_report_area_methods``).
"""

from __future__ import annotations

import numpy as np
import pytest
from flask_jwt_extended import create_access_token
from sqlalchemy import JSON, create_engine
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Session

from pulse_ep.core import database
from pulse_ep.core.epmap import EPMap
from pulse_ep.core.importers.carto import register_carto_scalars
from pulse_ep.core.measurement import MeasurementPoint
from pulse_ep.core.models import Base, ColormapModel, EPMapModel, persist_study
from pulse_ep.core.study import Study
from pulse_ep.mcp.anonymize import Anonymiser
from pulse_ep.mcp.client import PulseEpClient
from pulse_ep.mcp.tools import Tools
from pulse_ep.server import app as server

VERTICES = np.array([[0, 0, 0], [10, 0, 0], [0, 10, 0]], dtype=float)  # 0.5 cm²
WITH_POSITIONS, WITHOUT_POSITIONS, UNTYPED = 1, 2, 3


def _map(name: str) -> EPMap:
    return EPMap(name, "Area reply fixture", vertices=VERTICES, triangles=np.array([[0, 1, 2]]))


@pytest.fixture
def service(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'areas.db'}")
    for table in Base.metadata.tables.values():
        for column in table.columns:
            if isinstance(column.type, (ARRAY, JSONB)):
                monkeypatch.setattr(column, "type", JSON())
    monkeypatch.setattr(database, "_Session", lambda: Session(engine))
    monkeypatch.setattr(server, "REPORTS_DIR", str(tmp_path))
    Base.metadata.create_all(engine)

    # 1: a CARTO map from the two legacy columns (LAT, bipolar), measured at one vertex.
    measured = _map("measured")
    register_carto_scalars(measured, np.column_stack([[10.0, 20.0, 30.0], [0.25, 0.25, 0.25]]))
    measured.measurement_points = [MeasurementPoint(position=VERTICES[0], source_id="1")]
    # 2: the same field on a surface without any measurement position.
    bare = _map("no positions")
    bare.register_scalar("voltage_bipolar", np.full(3, 0.25), "voltage_bipolar")
    # 3: a field whose quantity is not known.
    untyped = _map("untyped")
    untyped.register_scalar("vendor_token", np.full(3, 0.25), "unknown")

    with database.get_db_session() as session:
        persist_study(session, Study("Area reply fixture", [measured, bare, untyped]))
        session.add(ColormapModel("bins", ["#fff"] * 2, [0, 1]))
    with server.app.app_context():
        token = create_access_token(identity="writer", additional_claims={"role": "user"})
    client = server.app.test_client()
    headers = {"Authorization": f"Bearer {token}"}

    def call(path, body=None):
        if body is None:
            return client.get(path, headers=headers)
        return client.post(path, json=body, headers=headers)

    try:
        with database.get_db_session() as session:
            ids = [m.id for m in session.query(EPMapModel).order_by(EPMapModel.id)]
        assert ids == [WITH_POSITIONS, WITHOUT_POSITIONS, UNTYPED]
        yield call
    finally:
        engine.dispose()


def _areas(service, **body):
    response = service("/calculate_areas_for_intervals", {"intervals": [[0, 100]], **body})
    assert response.status_code == 200, response.get_json()
    return response.get_json()


def test_reply_names_the_field_it_resolved_when_none_was_asked_for(service):
    reply = _areas(service, map_id=WITH_POSITIONS)
    assert reply["scalar_name"] == "activation_time"  # the map's primary field
    assert (reply["scalar_kind"], reply["scalar_unit"]) == ("activation_time", "ms")
    assert reply["area_unit"] == "cm^2"
    # The keys clients already check are unchanged.
    assert (reply["method"], reply["distance_threshold_mm"]) == ("triangle_mean", 5.0)
    assert reply["mask_applied"] is True


def test_reply_resolves_a_legacy_name_to_the_stored_quantity(service):
    reply = _areas(service, map_id=WITH_POSITIONS, scalar_name="vol")
    assert (reply["scalar_name"], reply["scalar_unit"]) == ("voltage_bipolar", "mV")


def test_reply_says_when_the_mask_was_not_applied(service):
    """Without measurement positions there is nothing to mask against."""
    reply = _areas(service, map_id=WITHOUT_POSITIONS)
    assert reply["distance_threshold_mm"] == 5.0  # what was asked, echoed as before
    assert reply["mask_applied"] is False
    assert reply["areas"] == pytest.approx([0.5])  # the whole face

    request = {"map_id": WITH_POSITIONS, "scalar_name": "voltage_bipolar"}
    masked = _areas(service, **request, method="piecewise_linear")
    assert masked["mask_applied"] is True
    assert masked["areas"] == pytest.approx([0.0])  # two vertices lie beyond 5 mm

    unmasked = _areas(service, **request, method="piecewise_linear", distance=None)
    assert unmasked["distance_threshold_mm"] is None
    assert unmasked["mask_applied"] is False
    assert unmasked["areas"] == pytest.approx([0.5])


def test_an_untyped_field_is_reported_as_such(service):
    reply = _areas(service, map_id=UNTYPED)
    assert reply["scalar_name"] == "vendor_token"
    assert (reply["scalar_kind"], reply["scalar_unit"]) == ("unknown", "")


def test_mesh_reply_gives_the_unit_for_a_legacy_name(service):
    response = service(f"/get_mesh_data?map_id={WITH_POSITIONS}&scalar_name=act&distance=none")
    assert response.status_code == 200, response.get_json()
    body = response.get_json()
    assert body["scalar_name"] == "act"  # echoed as asked
    assert body["scalar_unit"] == "ms"  # 0.6.0 and the candidate returned ""
    np.testing.assert_allclose(body["mesh_data"]["scalar_data"], [10.0, 20.0, 30.0])


def test_scalar_listing_states_how_the_lat_kind_was_settled(service):
    listing = service(f"/epmaps/{WITH_POSITIONS}/scalars").get_json()["scalars"]
    by_name = {entry["name"]: entry for entry in listing}
    assert by_name["activation_time"]["kind_basis"] == "inferred"
    assert by_name["voltage_bipolar"]["kind_basis"] is None
    assert all("kind_basis" in entry for entry in listing)  # one shape for every record


def test_mcp_tool_passes_on_what_the_server_evaluated(service, monkeypatch):
    client = PulseEpClient()
    monkeypatch.setattr(client, "post_json", lambda path, body: service(path, body).get_json())
    result = Tools(client, Anonymiser()).area_of_range(WITHOUT_POSITIONS, 0.0, 1.0)
    assert result["scalar_name"] == "voltage_bipolar"  # was null when no name was given
    assert (result["scalar_kind"], result["scalar_unit"]) == ("voltage_bipolar", "mV")
    assert result["mask_applied"] is False
    assert result["distance_threshold_mm"] == 5.0
    assert result["area"] == pytest.approx(0.5)


def test_mcp_tool_does_not_assume_what_an_older_service_did_not_say(monkeypatch):
    client = PulseEpClient()
    monkeypatch.setattr(client, "post_json", lambda path, body: {"areas": [0.5]})
    result = Tools(client, Anonymiser()).area_of_range(1, 0.0, 1.0, "voltage_bipolar")
    assert result["scalar_name"] == "voltage_bipolar"
    assert result["scalar_unit"] is None and result["mask_applied"] is None


# --- one rule for the distance -------------------------------------------------


@pytest.mark.parametrize("distance", [True, False, "5", "none", [5], float("nan"), -1])
def test_python_method_refuses_what_the_endpoints_refuse(distance):
    epmap = _map("m")
    epmap.register_scalar("voltage_bipolar", np.full(3, 0.25), "voltage_bipolar")
    with pytest.raises(ValueError, match="measurement-distance threshold"):
        epmap.calculate_areas_for_intervals([(0, 1)], "voltage_bipolar", distance)


@pytest.mark.parametrize("distance", [True, "5", "none", [5], -1])
def test_area_endpoint_and_report_refuse_the_same_distances(service, distance):
    area = service(
        "/calculate_areas_for_intervals",
        {"map_id": WITH_POSITIONS, "intervals": [[0, 1]], "distance": distance},
    )
    report = service(
        "/save_report",
        {"report_name": "r", "map_ids": [WITH_POSITIONS], "colormap_id": 1, "distance": distance},
    )
    assert (area.status_code, report.status_code) == (400, 400)
    assert service("/reports").get_json() == []


@pytest.mark.parametrize("distance", [0, 5, 2.5, None])
def test_area_endpoint_and_report_accept_the_same_distances(service, distance):
    area = service(
        "/calculate_areas_for_intervals",
        {"map_id": WITH_POSITIONS, "intervals": [[0, 1]], "distance": distance},
    )
    report = service(
        "/save_report",
        {"report_name": "r", "map_ids": [WITH_POSITIONS], "colormap_id": 1, "distance": distance},
    )
    assert (area.status_code, report.status_code) == (200, 200)
    (saved,) = service("/reports").get_json()
    assert saved["additional_data"]["distance"] == distance
