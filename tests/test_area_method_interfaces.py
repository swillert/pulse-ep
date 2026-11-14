"""The same synthetic face through authenticated REST and the MCP client."""

import importlib

import numpy as np
import pytest
from flask_jwt_extended import create_access_token

from pulse_ep import EPMap
from pulse_ep.mcp.anonymize import Anonymiser
from pulse_ep.mcp.client import PulseEpClient, PulseEpError
from pulse_ep.mcp.tools import Tools


@pytest.fixture
def area_service(monkeypatch):
    vertices = np.array([[0, 0, 0], [10, 0, 0], [0, 10, 0]], dtype=float)
    epmap = EPMap(
        "triangle",
        "synthetic",
        vertices=vertices,
        triangles=np.array([[0, 1, 2]]),
        xyz=vertices[:1],
    )
    epmap.register_scalar("voltage_bipolar", np.full(3, 0.25), "voltage_bipolar", "mV")
    module = importlib.import_module("pulse_ep.server.app")
    monkeypatch.setattr(module, "get_epmap_from_db", lambda map_id: epmap)
    monkeypatch.setitem(module.app.config, "JWT_SECRET_KEY", "synthetic-test-signing-key-" * 3)
    with module.app.app_context():
        token = create_access_token(identity="synthetic")
    client = module.app.test_client()

    def post(path, data=None):
        headers = {"Authorization": "Bearer " + token}
        if data is None:
            return client.get(path, headers=headers)
        return client.post(path, json=data, headers=headers)

    return post


@pytest.mark.parametrize(
    ("options", "method", "radius", "area"),
    [
        ({}, "triangle_mean", 5.0, 0.5),
        ({"method": "piecewise_linear"}, "piecewise_linear", 5.0, 0.0),
        ({"method": "piecewise_linear", "distance": None}, "piecewise_linear", None, 0.5),
        ({"method": "openep"}, "openep", None, 0.5),
        ({"method": "openep", "distance": None}, "openep", None, 0.5),
        ({"method": "openep", "distance": 0}, "openep", 0.0, 0.0),
        ({"method": "openep", "distance": 5}, "openep", 5.0, 0.0),
        ({"method": "openep", "distance": 10}, "openep", 10.0, 0.5),
    ],
)
def test_rest_method_and_support(area_service, options, method, radius, area):
    response = area_service(
        "/calculate_areas_for_intervals",
        {"map_id": 1, "intervals": [[0, 0.5]], "scalar_name": "voltage_bipolar", **options},
    )
    assert response.status_code == 200, response.get_json()
    result = response.get_json()
    assert result["areas"] == pytest.approx([area])
    assert result["method"] == method
    assert result["distance_threshold_mm"] == radius


def test_rest_rejects_unknown_method(area_service):
    response = area_service(
        "/calculate_areas_for_intervals",
        {"map_id": 1, "method": "arbitrary", "intervals": [[0, 0.5]]},
    )
    assert response.status_code == 400


def test_mcp_uses_same_strict_interval_and_echoes_server_settings(area_service, monkeypatch):
    client = PulseEpClient()
    monkeypatch.setattr(client, "post_json", lambda path, body: area_service(path, body).get_json())
    tools = Tools(client, Anonymiser())
    result = tools.area_of_range(1, 0.0, 0.25, "voltage_bipolar", method="openep")
    assert (result["area"], result["method"], result["distance_threshold_mm"]) == (
        0.0,
        "openep",
        None,
    )
    unmasked = tools.area_of_range(1, 0.0, 0.5, "voltage_bipolar", method="openep")
    masked = tools.area_of_range(1, 0.0, 0.5, "voltage_bipolar", distance=0, method="openep")
    assert unmasked["area"] == pytest.approx(0.5)
    assert masked["area"] == 0.0 and masked["distance_threshold_mm"] == 0


def test_mcp_refuses_unconfirmed_method_from_older_service(monkeypatch):
    client = PulseEpClient()
    monkeypatch.setattr(client, "post_json", lambda *args: {"areas": [0.5]})
    assert client.areas(1, [[0, 1]])["method"] == "triangle_mean"
    with pytest.raises(PulseEpError):
        client.areas(1, [[0, 1]], method="openep")


def test_mcp_advertises_supported_methods():
    pytest.importorskip("mcp")
    import anyio

    from pulse_ep.mcp.server import build_server

    server = build_server(Tools(object(), Anonymiser()), True)
    area = next(tool for tool in anyio.run(server.list_tools) if tool.name == "area_of_range")
    choice = area.inputSchema["properties"]["method"]
    assert set(choice["enum"]) == {"triangle_mean", "piecewise_linear", "openep"}
    assert choice["default"] == "triangle_mean"


def test_viewer_can_render_unmasked_scalar_on_a_map_with_measurements(area_service):
    response = area_service("/get_mesh_data?map_id=1&distance=none&scalar_name=voltage_bipolar")
    assert response.status_code == 200, response.get_json()
    values = response.get_json()["mesh_data"]["scalar_data"]
    assert len(values) > 0
    np.testing.assert_allclose(values, 0.25)


@pytest.mark.parametrize("radius", [-1, True, "0", [], 10**400, float("inf")])
def test_rest_rejects_invalid_json_radius(area_service, radius):
    response = area_service(
        "/calculate_areas_for_intervals",
        {"map_id": 1, "intervals": [[0, 1]], "distance": radius},
    )
    assert response.status_code == 400


@pytest.mark.parametrize("radius", ["-1", "nan", "inf", "invalid"])
def test_mesh_rejects_invalid_display_radius(area_service, radius):
    response = area_service("/get_mesh_data?map_id=1&distance=" + radius)
    assert response.status_code == 400


@pytest.mark.parametrize(
    "echo", [{}, {"distance_threshold_mm": 0}, {"distance_threshold_mm": False}]
)
def test_mcp_requires_explicit_unmasked_result(monkeypatch, echo):
    client = PulseEpClient()
    monkeypatch.setattr(
        client, "post_json", lambda *args: {"areas": [0], "method": "openep", **echo}
    )
    with pytest.raises(PulseEpError, match="radius"):
        client.areas(1, [[0, 1]], method="openep")


def test_mcp_rejects_boolean_echo_for_zero_radius(monkeypatch):
    client = PulseEpClient()
    monkeypatch.setattr(
        client,
        "post_json",
        lambda *args: {
            "areas": [0],
            "method": "openep",
            "distance_threshold_mm": False,
        },
    )
    with pytest.raises(PulseEpError, match="radius"):
        client.areas(1, [[0, 1]], method="openep", distance=0)
