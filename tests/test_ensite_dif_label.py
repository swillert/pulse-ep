"""A bare ``Contact_Mapping_Model.xml`` is typed from the label EnSite X writes
in front of ``<Map_data>``, and ``*_omni`` point tables resolve like ``*_bi``.

The label and the ``PP_omni`` table are as a clinical 6.0.0.683129 export
carries them; the numbers here are synthetic.
"""

import numpy as np
import pytest

from pulse_ep.core.importers.ensite import (
    EnsiteImporter,
    _dxl_measurement_name,
    _dxl_quantity,
    dif_map_label,
    parse_dif,
    parse_ensite_map_pp,
    scalar_kind_for,
    split_polarity,
)
from pulse_ep.core.importers.source import DirSource

LABEL = "DxL map P-P Voltage (omni)"


def dif(label: str | None) -> str:
    comment = f"<!-- Data values at each vertex of {label} -->" if label else ""
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<DIF><DIFHeader><Version>SJM_DIF_5.0</Version></DIFHeader><DIFBody><Volumes number="1">
<Volume name="Surface1" color="">
<!-- St. Jude Medical Dx Landmark Geo data export; file format revision 0 -->
<Vertices number="3">0 0 0 10 0 0 0 10 0</Vertices>
{comment}
<Map_data number="3">0.2 0.4 1.6</Map_data>
<!-- Map_status for each vertex: 0=good, 1=scar (lowV_id), 2=unsampled (beyond InterpDist) -->
<Map_status number="3">0 2 0</Map_status>
<Polygons number="1">1 2 3</Polygons>
</Volume></Volumes></DIFBody></DIF>"""


def test_label_is_read_from_the_comment_in_front_of_map_data():
    (volume,) = parse_dif(dif(LABEL))
    assert volume.map_label == LABEL
    assert dif_map_label(dif(LABEL)) == LABEL
    assert parse_dif(dif(None))[0].map_label is None
    assert dif_map_label(dif(None)) is None


def test_a_comment_elsewhere_in_the_volume_does_not_type_the_array():
    text = dif(None).replace(
        '<Polygons number="1">',
        f'<!-- Data values at each vertex of {LABEL} --><Polygons number="1">',
    )
    assert parse_dif(text)[0].map_label is None
    assert dif_map_label(text) is None


def test_bare_file_with_known_label_becomes_bipolar_voltage_in_mv(tmp_path):
    (tmp_path / "Contact_Mapping_Model.xml").write_text(dif(LABEL))
    source = DirSource(tmp_path)
    reader = EnsiteImporter()
    plan = reader.prepare(source)
    (planned,) = plan.studies[0].maps
    assert planned.scalar_fields == {"voltage_bipolar": "voltage_bipolar"}
    assert planned.issues == []
    (study,) = reader.commit(plan, source)
    field = study.epmaps[0].get_field("voltage_bipolar")
    assert (field.kind, field.unit) == ("voltage_bipolar", "mV")
    assert LABEL in field.source  # "omni" survives beside the coarser kind
    np.testing.assert_array_equal(field.values, [0.2, 0.4, 1.6])
    np.testing.assert_array_equal(field.status_mask, [True, False, True])
    assert study.epmaps[0].primary_scalar() == "voltage_bipolar"


@pytest.mark.parametrize("label", [None, "DxL map LAT Isochronal", "P-P Voltage"])
def test_absent_or_unlisted_label_leaves_the_array_untyped_and_says_so(tmp_path, label):
    (tmp_path / "Contact_Mapping_Model.xml").write_text(dif(label))
    source = DirSource(tmp_path)
    reader = EnsiteImporter()
    plan = reader.prepare(source)
    (planned,) = plan.studies[0].maps
    assert planned.scalar_fields == {"ensite_map_data": "unknown"}
    assert len(planned.issues) == 1 and "not identified" in planned.issues[0]
    (study,) = reader.commit(plan, source)
    field = study.epmaps[0].get_field("ensite_map_data")
    assert (field.kind, field.unit) == ("unknown", "")


def test_file_name_still_decides_when_it_says_something(tmp_path):
    (tmp_path / "Contact_Mapping_Model-unipolar.xml").write_text(dif(LABEL))
    source = DirSource(tmp_path)
    reader = EnsiteImporter()
    plan = reader.prepare(source)
    assert plan.studies[0].maps[0].scalar_fields == {"voltage_unipolar": "voltage_unipolar"}
    (study,) = reader.commit(plan, source)
    assert set(study.epmaps[0].scalar_fields) == {"voltage_unipolar"}
    assert scalar_kind_for({"raw_name": "Contact_Mapping_Model_LAT", "polarity": None}, LABEL) == (
        "activation_time"
    )


@pytest.mark.parametrize(
    ("map_type", "kind", "name"),
    [
        ("PP_omni", "voltage_bipolar", "voltage_bipolar"),
        ("LAT_omni", "activation_time", "activation_time"),
        ("Score_omni", "map_score", "map_score"),
        ("CFEmean_omni", "cfe_mean", "cfe_mean"),
        ("CFEstdDev_omni", "cfe_stddev", "cfe_stddev"),
        ("Fractionation_omni", "fractionation", "fractionation"),
        ("PFreq_omni", "peak_frequency", "peak_frequency"),
        ("PNeg_omni", "voltage_peak_negative", "voltage_peak_negative"),
        # No lexicon entry and no unit in the export: kept under the raw column.
        ("CV_omni", "unknown", "CV"),
        ("CVConfidence_omni", "unknown", "CV Confidence"),
    ],
)
def test_omni_point_tables_resolve_like_bipolar_ones(map_type, kind, name):
    assert _dxl_quantity(map_type) == kind
    column = name if kind == "unknown" else "value"
    assert _dxl_measurement_name(map_type, kind, column) == name


def test_omni_is_not_a_file_grouping_polarity():
    # An ``-omni`` DIF file must not merge into a bi/uni pair by this change.
    assert split_polarity("Contact_Mapping_Model-omni") == ("Contact_Mapping_Model-omni", None)


def test_omni_point_table_yields_typed_measurements():
    table = "\n".join(
        [
            "Export Data Element: DxL",
            "Data starts in row,6",
            "Map name:,Model\tMAP",
            "Map type:,PP_omni",
            "*",
            "Rov trace,(Point #),surface x,surface y,surface z,utilized,P-P,P-P valid,adjTime (ms)",
            "A,1,0,0,0,1,0.25,1,0",
            "A,2,10,0,0,0,1.75,1,0",
            "EOF",
        ]
    )
    points = parse_ensite_map_pp(table, name="Contact_Mapping/Map_PP_omni.csv")
    assert [p.get("voltage_bipolar") for p in points] == [0.25, 1.75]
    measurement = points[0].measurements["voltage_bipolar"]
    assert (measurement.kind, measurement.unit) == ("voltage_bipolar", "mV")
