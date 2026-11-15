"""DxL point rows for which the system recorded no location.

Two clinical 6.0.0.683129 exports carry them: the first accepted point of one
(1 of 6 024 rows) and the whole first freeze group of the other (24 of 3 306).
Roving electrode, surface projection and normal are all exactly ``0``, the row
is flagged as not utilised, and its value and signal are otherwise present.
Numbers here are synthetic.
"""

import numpy as np

from pulse_ep.core.importers.ensite import (
    EnsiteImporter,
    dxl_rows_without_position,
    parse_ensite_map_pp,
)
from pulse_ep.core.importers.source import DirSource

HEADER = (
    "Rov trace,Electrodes,Channels,Freeze Grp #,(Point #),Ref trace, Ref2 trace,"
    "roving x,roving y,roving z,surface x,surface y,surface z,normal x,normal y,normal z,"
    "displayed,utilized,gold-starred,P-P,P-P valid,refTime (abs),adjTime (ms)"
)


def table(rows, map_type="PP_bi"):
    """``rows``: ``(point id, roving xyz, surface xyz, utilized, value)``."""
    lines = [
        "Export File Version: 11",
        "Export Data Element: DxL",
        "Data starts in row,6",  # the header row, as the export counts it
        "Map name:,Model\tMAP",
        f"Map type:,{map_type}",
        HEADER,
    ]
    for pid, roving, surface, utilized, value in rows:
        normal = (0, 0, 0) if not any(surface) and not any(roving) else (0, 0, 1)
        cells = ["T1-T2", "1 2", "5 6", "1", str(pid), "REF", ""]
        cells += [f"{x:.3f}" for x in (*roving, *surface, *normal)]
        cells += ["1", str(utilized), "0", f"{value:.3f}", "1", "1000.5", "0"]
        lines.append(",".join(cells))
    lines.append("EOF")
    return "\n".join(lines) + "\n"


ZERO = (0.0, 0.0, 0.0)
ROWS = [
    (1, ZERO, ZERO, 0, 0.731),  # no location: the first accepted point
    (2, (40.0, 41.0, 42.0), (40.5, 41.0, 42.0), 1, 0.250),
    (3, (50.0, 41.0, 42.0), (50.5, 41.0, 42.0), 0, 1.750),  # not utilised, but located
    (4, (50.0, 51.0, 42.0), (50.5, 51.0, 42.0), 1, 0.900),
]

DIF = """<?xml version="1.0" encoding="UTF-8"?>
<DIF><DIFHeader><Version>SJM_DIF_5.0</Version></DIFHeader><DIFBody><Volumes number="1">
<Volume name="Surface1" color="">
<Vertices number="4">0 0 0 40.5 41 42 50.5 41 42 50.5 51 42</Vertices>
<!-- Data values at each vertex of DxL map P-P Voltage (bi) -->
<Map_data number="4">0.2 0.4 1.6 0.9</Map_data>
<Map_status number="4">0 0 0 0</Map_status>
<Polygons number="2">1 2 3 2 3 4</Polygons>
</Volume></Volumes></DIFBody></DIF>"""


def test_a_row_without_a_recorded_position_does_not_become_a_point():
    points = parse_ensite_map_pp(table(ROWS), name="Contact_Mapping/Map_PP_bi.csv")
    assert [p.source_id for p in points] == ["2", "3", "4"]
    assert [p.index for p in points] == [1, 2, 3]  # still the row number in the table
    assert not any(np.all(p.position == 0) for p in points)
    assert dxl_rows_without_position(table(ROWS)) == (4, 1)


def test_points_the_system_did_not_utilise_are_kept_when_they_have_a_position():
    points = parse_ensite_map_pp(table(ROWS))
    not_utilised = next(p for p in points if p.source_id == "3")
    np.testing.assert_array_equal(not_utilised.position, [50.5, 41.0, 42.0])
    assert not_utilised.get("voltage_bipolar") == 1.75


def test_only_both_triples_at_zero_mean_no_position():
    rows = [
        (1, (5.0, 0.0, 0.0), ZERO, 1, 0.5),  # projected onto a vertex at the origin
        (2, ZERO, (0.0, 3.0, 0.0), 1, 0.5),  # electrode at the origin of the frame
    ]
    assert [p.source_id for p in parse_ensite_map_pp(table(rows))] == ["1", "2"]
    assert dxl_rows_without_position(table(rows)) == (2, 0)


def test_a_table_without_roving_columns_cannot_show_the_pattern_and_keeps_its_rows():
    text = "\n".join(
        [
            "Data starts in row,3",
            "Map type:,PP_bi",
            "Rov trace,(Point #),surface x,surface y,surface z,P-P,P-P valid",
            "A,1,0,0,0,0.25,1",
            "A,2,10,0,0,1.75,1",
            "EOF",
        ]
    )
    assert [p.source_id for p in parse_ensite_map_pp(text)] == ["1", "2"]
    assert dxl_rows_without_position(text) == (2, 0)


def test_the_plan_counts_them_and_the_map_is_not_measured_at_the_origin(tmp_path):
    (tmp_path / "Contact_Mapping").mkdir()
    (tmp_path / "Contact_Mapping_Model.xml").write_text(DIF)
    for channel in ("PP_bi", "LAT_bi"):
        (tmp_path / "Contact_Mapping" / f"Map_{channel}.csv").write_text(table(ROWS, channel))
    source = DirSource(tmp_path)
    reader = EnsiteImporter()
    plan = reader.prepare(source)
    (planned,) = plan.studies[0].maps
    assert planned.issues == [
        "1 of 4 point rows have no recorded position (roving and surface coordinates all zero); "
        "not imported as points"
    ]
    (study,) = reader.commit(plan, source)
    (epmap,) = study.epmaps
    assert len(epmap.measurement_points) == 3
    positions = epmap.measurement_positions()
    assert np.linalg.norm(positions, axis=1).min() > 50
    # Vertex 0 lies at the origin. With the row read as a position it counted
    # as a measured site and its neighbourhood passed the distance mask.
    epmap.generate_anatomical_pv_mesh(simplify=False)
    snapped, _ = epmap.project_measurements_to_mesh()
    assert sorted(np.asarray(snapped).tolist()) == [1, 2, 3]
    masked = epmap.calculate_areas_for_intervals(
        [(0.0, 1.0e9)], scalar_name="voltage_bipolar", distance=5.0, method="openep"
    )
    whole = epmap.calculate_areas_for_intervals(
        [(0.0, 1.0e9)], scalar_name="voltage_bipolar", distance=None, method="openep"
    )
    # Only the face of the three measured vertices is supported at 5 mm: half
    # of a 10 mm square, in cm².
    assert masked[0] == 0.5 and whole[0] > masked[0]


def test_a_complete_table_adds_nothing_to_the_plan(tmp_path):
    (tmp_path / "Contact_Mapping").mkdir()
    (tmp_path / "Contact_Mapping_Model.xml").write_text(DIF)
    (tmp_path / "Contact_Mapping" / "Map_PP_bi.csv").write_text(table(ROWS[1:]))
    (planned,) = EnsiteImporter().prepare(DirSource(tmp_path)).studies[0].maps
    assert planned.issues == []
