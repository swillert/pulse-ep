"""Native surface structure and scientific field semantics."""

import numpy as np
import pytest

from pulse_ep.core.epmap import EPMap
from pulse_ep.core.importers.carto import populate_carto_mesh
from pulse_ep.core.importers.ensite import EnsiteImporter
from pulse_ep.core.importers.source import DirSource

CARTO = """#TriangulatedMeshVersion2.0
[GeneralAttributes]
NumVertex = 3
NumTriangle = 1
NumVertexColors = 0
[VerticesSection]
; X Y Z NormalX NormalY NormalZ GroupID
0 = 0 0 0 0 0 1 0
1 = 1 0 0 0 0 1 0
2 = 0 1 0 0 0 1 0
[TrianglesSection]
; Vertex0 Vertex1 Vertex2 NormalX NormalY NormalZ GroupID
0 = 0 1 2 0 0 1 0
[VerticesAttributesSection]
; SCAR
0 = 0
1 = 1
2 = 0
"""


def test_carto_zero_colours_keeps_geometry_and_flags(tmp_path):
    mesh = tmp_path / "anatomy.mesh"
    mesh.write_text(CARTO)
    ep = EPMap("surface", "test")
    populate_carto_mesh(ep, str(mesh))
    np.testing.assert_array_equal(ep.triangles, [[0, 1, 2]])
    np.testing.assert_array_equal(ep.vertices, [[0, 0, 0], [1, 0, 0], [0, 1, 0]])
    np.testing.assert_array_equal(ep.get_scalar("SCAR"), [0, 1, 0])
    assert ep.get_field("voltage_bipolar") is None
    assert ep.act_bip is None


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("NumVertexColors = 0", "NumVertexColors = 1", "VerticesColorsSection"),
        ("0 = 0 1 2 0 0 1 0", "0 = -1 1 2 0 0 1 0", "outside"),
    ],
)
def test_carto_malformed_mesh_fails_explicitly(tmp_path, old, new, message):
    mesh = tmp_path / "invalid.mesh"
    mesh.write_text(CARTO.replace(old, new))
    with pytest.raises(ValueError, match=message):
        populate_carto_mesh(EPMap("surface", "test"), str(mesh))


DIF = """<DIF><DIFHeader><Version>SJM_DIF_5.0</Version></DIFHeader><DIFBody>
<Volumes><Volume name="surface"><Vertices number="3">0 0 0 1 0 0 0 1 0</Vertices>
<Polygons number="1">1 2 3</Polygons><Map_data number="3">1 2 3</Map_data>
<Map_status number="3">0 2 0</Map_status></Volume></Volumes></DIFBody></DIF>"""


@pytest.mark.parametrize(
    ("suffix", "field", "kind", "unit"),
    [
        ("", "ensite_map_data", "unknown", ""),
        ("-bipolar", "voltage_bipolar", "voltage_bipolar", "mV"),
        ("_LAT-bipolar", "activation_time", "activation_time", "ms"),
    ],
)
def test_surface_quantity_survives_plan_and_commit(tmp_path, suffix, field, kind, unit):
    (tmp_path / f"Contact_Mapping_Model{suffix}.xml").write_text(DIF)
    src = DirSource(tmp_path)
    reader = EnsiteImporter()
    plan = reader.prepare(src)
    assert plan.studies[0].maps[0].scalar_fields == {field: kind}
    (study,) = reader.commit(plan, src)
    (surface,) = study.epmaps
    data = surface.get_field(field)
    assert (data.kind, data.unit) == (kind, unit)
    np.testing.assert_array_equal(data.values, [1, 2, 3])
    np.testing.assert_array_equal(data.status_mask, [True, False, True])


def test_equal_vertices_with_different_connectivity_stay_separate(tmp_path):
    (tmp_path / "Contact_Mapping_Model-bipolar.xml").write_text(DIF)
    (tmp_path / "Contact_Mapping_Model-unipolar.xml").write_text(
        DIF.replace(">1 2 3</Polygons>", ">1 3 2</Polygons>")
    )
    (study,) = EnsiteImporter().parse(DirSource(tmp_path))
    meshes = {next(iter(m.scalar_fields)): m for m in study.epmaps}
    assert set(meshes) == {"voltage_bipolar", "voltage_unipolar"}
    np.testing.assert_array_equal(meshes["voltage_bipolar"].triangles, [[0, 1, 2]])
    np.testing.assert_array_equal(meshes["voltage_unipolar"].triangles, [[0, 2, 1]])
