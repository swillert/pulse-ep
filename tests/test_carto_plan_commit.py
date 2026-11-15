"""What a reviewed CARTO plan commits: colourless surfaces, forced maps, declarations.

Through ``CartoImporter.prepare`` / ``commit`` — the path of the import queue —
and into ORM rows, on a synthetic export written here. The mesh parser alone
is covered in ``test_native_surfaces_r1.py``.
"""

from __future__ import annotations

import numpy as np
import pytest

from pulse_ep.core.importers.carto import CartoImporter
from pulse_ep.core.importers.source import DirSource
from pulse_ep.core.models import EPMapModel
from pulse_ep.core.scalar_field import (
    ACTIVATION_TIME,
    KIND_DECLARED,
    KIND_INFERRED,
    PACEMAP_SCORE,
    ScalarField,
)

_GEOMETRY = """#TriangulatedMeshVersion2.0

[GeneralAttributes]
NumVertex              = 4
NumTriangle            = 2
NumVertexColors        = {n_colors}

[VerticesSection]
;                   X             Y             Z        NormalX   NormalY   NormalZ  GroupID

       0 =         0.000         0.000         0.000     0.00000   0.00000   1.00000        0
       1 =         1.000         0.000         0.000     0.00000   0.00000   1.00000        0
       2 =         0.000         1.000         0.000     0.00000   0.00000   1.00000        0
       3 =         1.000         1.000         0.000     0.00000   0.00000   1.00000        0

[TrianglesSection]
;           Vertex0  Vertex1  Vertex2     NormalX   NormalY   NormalZ  GroupID

       0 =        0        1        2    0.00000   0.00000   1.00000        0
       1 =        1        3        2    0.00000   0.00000   1.00000        0
"""

_COLOURS = """
[VerticesColorsSection]
; Color Value= -10000 indicates invalid data for this coloring for this point
;      Unipolar       Bipolar           LAT

       0 =      1.00000      0.50000    -90.00000
       1 =      2.00000      1.00000    -80.00000
       2 =      3.00000      1.50000    -70.00000
       3 =      4.00000      2.00000    -60.00000
"""

COLOURED = _GEOMETRY.format(n_colors=3) + _COLOURS
COLOURLESS = _GEOMETRY.format(n_colors=0)

_POINT = """<Point ID="{pid}" Date="01/01/00" Time="00:00:00">
    <Annotations StartTime="100000" Reference_Annotation="2000" Map_Annotation="{ann}" />
    <WOI From="13" To="100" />
    <Voltages Unipolar="3.363" Bipolar="4.155" />
</Point>"""

_POSITIONS = ("0 0 0", "1 0 0", "0 1 0", "0.5 0.5 0", "0.2 0.2 0")


def _map(name: str, n_points: int) -> str:
    points = "".join(f'<Point Id="{i + 1}" Position3D="{_POSITIONS[i]}"/>' for i in range(n_points))
    return (
        f'<Map Name="{name}" FileNames="{name}.mesh">'
        f'<CartoPoints Count="{n_points}">{points}</CartoPoints></Map>'
    )


def _export(tmp_path, maps: dict[str, tuple[str, int]]):
    """``maps``: name -> (mesh text, number of points). Returns the export directory."""
    d = tmp_path / "Export" / "Pat" / "Visit" / "Study"
    d.mkdir(parents=True)
    catalogue = "".join(_map(name, n) for name, (_, n) in maps.items())
    (d / "Study.xml").write_text(
        f'<Study name="S"><Maps>{catalogue}</Maps></Study>', encoding="utf-8"
    )
    for name, (mesh, n_points) in maps.items():
        (d / f"{name}.mesh").write_text(mesh, encoding="latin-1")
        if not n_points:
            continue  # no point catalogue for a surface without points
        (d / f"{name}_Points_Export.xml").write_text(
            f'<Points Map_Name="{name}">'
            + "".join(
                f'<Point ID="{i + 1}" File_Name="{name}_P{i + 1}_Point_Export.xml"/>'
                for i in range(n_points)
            )
            + "</Points>",
            encoding="utf-8",
        )
        for i in range(n_points):
            (d / f"{name}_P{i + 1}_Point_Export.xml").write_text(
                _POINT.format(pid=i + 1, ann=1903 + i), encoding="utf-8"
            )
    return d


def _plan_map(plan, name):
    (study,) = plan.studies
    return next(m for m in study.maps if m.map_name == name)


def _committed(importer, plan, source) -> dict:
    studies = importer.commit(plan, source)
    return {m.map_name: m for study in studies for m in study.epmaps}


# --- colourless surfaces (NumVertexColors = 0) -------------------------------


def test_colourless_surface_with_points_is_imported_as_geometry(tmp_path):
    source = DirSource(_export(tmp_path, {"1-Anatomy": (COLOURLESS, 5)}))
    importer = CartoImporter()
    plan = importer.prepare(source)
    assert _plan_map(plan, "1-Anatomy").include is True

    epmap = _committed(importer, plan, source)["1-Anatomy"]
    assert np.asarray(epmap.vertices).shape == (4, 3)
    assert np.asarray(epmap.triangles).shape == (2, 3)
    assert epmap.scalar_fields == {}  # a surface, and no measurement field invented for it
    assert epmap.act_bip is None
    assert len(epmap.measurement_points) == 5

    row = EPMapModel.from_epmap(epmap, study_id=1)
    assert row.act_bip is None
    assert not row.scalar_fields
    assert np.asarray(row.vertices).shape == (4, 3)
    restored = row.to_epmap(include_points=False)
    assert restored.primary_scalar() is None
    restored.generate_anatomical_pv_mesh(simplify=False)
    assert restored.area_of_surface() == pytest.approx(0.01)  # 1 mm² in cm²
    with pytest.raises(ValueError, match="no scalar fields"):
        restored.calculate_areas_for_intervals([(0.0, 1.0)])


def test_surface_without_points_is_proposed_unselected_and_imported_when_selected(tmp_path):
    source = DirSource(_export(tmp_path, {"1-PM": (COLOURED, 5), "2-Shell": (COLOURLESS, 0)}))
    importer = CartoImporter()

    plan = importer.prepare(source)
    shell = _plan_map(plan, "2-Shell")
    assert shell.include is False
    assert shell.issues == ["only 0 points — skipped unless selected"]
    assert set(_committed(importer, plan, source)) == {"1-PM"}  # the default leaves it out

    plan = importer.prepare(source)
    _plan_map(plan, "2-Shell").include = True  # the reviewer's choice
    maps = _committed(importer, plan, source)
    assert set(maps) == {"1-PM", "2-Shell"}
    shell_map = maps["2-Shell"]
    assert np.asarray(shell_map.triangles).shape == (2, 3)
    assert shell_map.scalar_fields == {}
    assert shell_map.measurement_points == []
    row = EPMapModel.from_epmap(shell_map, study_id=1)
    assert not row.scalar_fields and row.act_bip is None
    restored = row.to_epmap(include_points=False)
    restored.generate_anatomical_pv_mesh(simplify=False)
    assert restored.area_of_surface() == pytest.approx(0.01)


def test_direct_parse_keeps_the_five_point_threshold(tmp_path):
    source = DirSource(_export(tmp_path, {"1-PM": (COLOURED, 5), "2-Shell": (COLOURLESS, 0)}))
    (study,) = CartoImporter().parse(source)
    assert [m.map_name for m in study.epmaps] == ["1-PM"]


# --- the LAT slot: declared or inferred --------------------------------------


@pytest.mark.parametrize(
    ("declared", "kind", "basis", "values"),
    [
        (None, PACEMAP_SCORE, KIND_INFERRED, [90.0, 80.0, 70.0, 60.0]),
        (PACEMAP_SCORE, PACEMAP_SCORE, KIND_DECLARED, [90.0, 80.0, 70.0, 60.0]),
        (ACTIVATION_TIME, ACTIVATION_TIME, KIND_DECLARED, [-90.0, -80.0, -70.0, -60.0]),
    ],
)
def test_the_stored_field_records_whether_its_kind_was_declared(
    tmp_path, declared, kind, basis, values
):
    source = DirSource(_export(tmp_path, {"1-PM": (COLOURED, 5)}))
    importer = CartoImporter()
    plan = importer.prepare(source)
    _plan_map(plan, "1-PM").carto_primary_kind = declared

    epmap = _committed(importer, plan, source)["1-PM"]
    field = epmap.get_field(kind)
    assert field.source == "carto:LAT"
    assert field.kind_basis == basis
    np.testing.assert_allclose(field.values, values)
    # Columns whose quantity the export names carry no such note.
    assert epmap.get_field("voltage_bipolar").kind_basis is None

    stored = EPMapModel.from_epmap(epmap, study_id=1).scalar_fields
    assert stored[kind]["kind_basis"] == basis
    assert "kind_basis" not in stored["voltage_bipolar"]
    assert ScalarField.from_dict(stored[kind]).kind_basis == basis


def test_fields_stored_before_this_release_load_without_a_basis():
    legacy = {"values": [1.0], "kind": PACEMAP_SCORE, "unit": "%", "status_mask": None}
    field = ScalarField.from_dict({**legacy, "source": "carto:LAT"})
    assert field.kind_basis is None
    assert "kind_basis" not in field.to_dict()


def test_a_declaration_that_reaches_no_map_fails_the_commit(tmp_path):
    source = DirSource(_export(tmp_path, {"1-PM": (COLOURED, 5)}))
    importer = CartoImporter()
    plan = importer.prepare(source)
    _plan_map(plan, "1-PM").carto_primary_kind = ACTIVATION_TIME
    # The plan names the study differently from what the decode yields — as a
    # plan edited by hand, or prepared from another copy of the export, would.
    plan.studies[0].study_name = "another-study"

    with pytest.raises(ValueError, match="could not be applied.*'1-PM'.*'another-study'"):
        importer.commit(plan, source)


def test_a_declaration_for_an_unreadable_map_fails_the_commit(tmp_path):
    export = _export(tmp_path, {"1-PM": (COLOURED, 5), "2-AT": (COLOURED, 5)})
    (export / "2-AT.mesh").write_text("not a mesh", encoding="latin-1")
    source = DirSource(export)
    importer = CartoImporter()
    plan = importer.prepare(source)
    _plan_map(plan, "2-AT").carto_primary_kind = ACTIVATION_TIME

    with pytest.raises(ValueError, match="could not be applied.*'2-AT'"):
        importer.commit(plan, source)
