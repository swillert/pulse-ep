"""A DIF surface array is typed from the file name and from the label EnSite X
writes in front of ``<Map_data>``; ``*_omni`` point tables resolve like ``*_bi``.

The labels and the ``PP_omni`` table are as three clinical 6.0.0.683129 exports
carry them (ten ``Contact_Mapping_Model*.xml`` files: omni 1, bi 5, uni 4); the
numbers here are synthetic.
"""

import numpy as np
import pytest

from pulse_ep.core.importers.ensite import (
    TYPED_BY_LABEL,
    TYPED_BY_NAME,
    TYPED_BY_NAME_AND_LABEL,
    TYPED_BY_NOTHING,
    TYPING_CONFLICT,
    EnsiteImporter,
    _dxl_measurement_name,
    _dxl_quantity,
    dif_map_label,
    dif_typing,
    parse_dif,
    parse_ensite_map_pp,
    parse_map_descriptor,
    scalar_kind_for,
    split_polarity,
)
from pulse_ep.core.importers.lexicon import ENSITE_DIF_MAP_LABELS
from pulse_ep.core.importers.source import DirSource

LABEL = "DxL map P-P Voltage (omni)"
LABEL_BI = "DxL map P-P Voltage (bi)"
LABEL_UNI = "DxL map P-P Voltage (uni)"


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
    # "omni" survives beside the coarser kind, with what the kind rests on
    assert field.source.endswith(f"[DIF: {LABEL}; kind from {TYPED_BY_LABEL}]")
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


def test_the_lexicon_holds_the_three_labels_seen_and_no_other():
    assert dict(ENSITE_DIF_MAP_LABELS) == {
        "dxl map p-p voltage (omni)": "voltage_bipolar",
        "dxl map p-p voltage (bi)": "voltage_bipolar",
        "dxl map p-p voltage (uni)": "voltage_unipolar",
    }


@pytest.mark.parametrize(
    ("file", "label", "kind", "basis"),
    [
        # bare name: the label decides
        ("Contact_Mapping_Model.xml", LABEL, "voltage_bipolar", TYPED_BY_LABEL),
        ("Contact_Mapping_Model.xml", LABEL_BI, "voltage_bipolar", TYPED_BY_LABEL),
        ("Contact_Mapping_Model.xml", LABEL_UNI, "voltage_unipolar", TYPED_BY_LABEL),
        (
            "Contact_Mapping_Model.xml",
            "  dxl MAP  p-p voltage (BI) ",
            "voltage_bipolar",
            TYPED_BY_LABEL,
        ),
        # name and label say the same
        ("Contact_Mapping_Model_X-bi.xml", LABEL_BI, "voltage_bipolar", TYPED_BY_NAME_AND_LABEL),
        ("Contact_Mapping_Model_X-uni.xml", LABEL_UNI, "voltage_unipolar", TYPED_BY_NAME_AND_LABEL),
        ("Contact_Mapping_Model_X-bipolar.xml", LABEL, "voltage_bipolar", TYPED_BY_NAME_AND_LABEL),
        # only the name says something the reader understands
        ("Contact_Mapping_Model_X-uni.xml", None, "voltage_unipolar", TYPED_BY_NAME),
        (
            "Contact_Mapping_Model_X-uni.xml",
            "DxL map LAT Isochronal",
            "voltage_unipolar",
            TYPED_BY_NAME,
        ),
        ("Contact_Mapping_Model_LAT.xml", None, "activation_time", TYPED_BY_NAME),
        # neither
        ("Contact_Mapping_Model.xml", None, "unknown", TYPED_BY_NOTHING),
        ("Contact_Mapping_Model.xml", "P-P Voltage", "unknown", TYPED_BY_NOTHING),
        # they contradict each other: neither is used
        ("Contact_Mapping_Model_X-bi.xml", LABEL_UNI, "unknown", TYPING_CONFLICT),
        ("Contact_Mapping_Model_X-uni.xml", LABEL_BI, "unknown", TYPING_CONFLICT),
        ("Contact_Mapping_Model-unipolar.xml", LABEL, "unknown", TYPING_CONFLICT),
        ("Contact_Mapping_Model_LAT.xml", LABEL_BI, "unknown", TYPING_CONFLICT),
    ],
)
def test_name_and_label_are_resolved_separately_and_then_compared(file, label, kind, basis):
    typing = dif_typing(parse_map_descriptor(file), label)
    assert (typing.kind, typing.basis) == (kind, basis)
    assert scalar_kind_for(parse_map_descriptor(file), label) == kind


def test_agreeing_name_and_label_type_a_pair_and_say_what_they_rest_on(tmp_path):
    (tmp_path / "Contact_Mapping_Model_X-bi.xml").write_text(dif(LABEL_BI))
    (tmp_path / "Contact_Mapping_Model_X-uni.xml").write_text(dif(LABEL_UNI))
    source = DirSource(tmp_path)
    reader = EnsiteImporter()
    plan = reader.prepare(source)
    (planned,) = plan.studies[0].maps
    assert planned.scalar_fields == {
        "voltage_bipolar": "voltage_bipolar",
        "voltage_unipolar": "voltage_unipolar",
    }
    assert planned.issues == []
    (study,) = reader.commit(plan, source)
    (epmap,) = study.epmaps
    for name, label in (("voltage_bipolar", LABEL_BI), ("voltage_unipolar", LABEL_UNI)):
        field = epmap.get_field(name)
        assert (field.kind, field.unit) == (name, "mV")
        assert field.source.endswith(f"[DIF: {label}; kind from {TYPED_BY_NAME_AND_LABEL}]")


def test_a_name_that_contradicts_its_label_is_left_untyped_and_the_plan_says_so(tmp_path):
    (tmp_path / "Contact_Mapping_Model_X-bi.xml").write_text(dif(LABEL_UNI))
    source = DirSource(tmp_path)
    reader = EnsiteImporter()
    plan = reader.prepare(source)
    (planned,) = plan.studies[0].maps
    assert planned.scalar_fields == {"ensite_map_data": "unknown"}
    (issue,) = planned.issues
    assert "file name says voltage_bipolar" in issue
    assert f"DIF label {LABEL_UNI!r} says voltage_unipolar" in issue
    assert "neither is used" in issue
    (study,) = reader.commit(plan, source)
    (epmap,) = study.epmaps
    assert set(epmap.scalar_fields) == {"ensite_map_data"}  # what the plan announced
    field = epmap.get_field("ensite_map_data")
    assert (field.kind, field.unit) == ("unknown", "")
    assert "file name says voltage_bipolar, label says voltage_unipolar; untyped" in field.source
    np.testing.assert_array_equal(field.values, [0.2, 0.4, 1.6])  # kept, not dropped


def test_a_swapped_pair_keeps_both_arrays_under_distinct_untyped_names(tmp_path):
    # Both files of a pair contradict their labels. Left to the kind alone they
    # would be registered under one name and the second would replace the first.
    (tmp_path / "Contact_Mapping_Model_X-bi.xml").write_text(dif(LABEL_UNI))
    (tmp_path / "Contact_Mapping_Model_X-uni.xml").write_text(
        dif(LABEL_BI).replace("0.2 0.4 1.6", "5 6 7")
    )
    source = DirSource(tmp_path)
    reader = EnsiteImporter()
    plan = reader.prepare(source)
    (planned,) = plan.studies[0].maps
    assert planned.scalar_fields == {"ensite_map_data": "unknown", "ensite_map_data_2": "unknown"}
    assert len(planned.issues) == 2 and all("neither is used" in i for i in planned.issues)
    (study,) = reader.commit(plan, source)
    (epmap,) = study.epmaps
    np.testing.assert_array_equal(epmap.get_field("ensite_map_data").values, [0.2, 0.4, 1.6])
    np.testing.assert_array_equal(epmap.get_field("ensite_map_data_2").values, [5, 6, 7])


def test_two_files_of_one_group_with_the_same_kind_do_not_overwrite_each_other(tmp_path):
    (tmp_path / "Contact_Mapping_Model_X-bi.xml").write_text(dif(LABEL_BI))
    (tmp_path / "Contact_Mapping_Model_X-bipolar.xml").write_text(
        dif(LABEL_BI).replace("0.2 0.4 1.6", "5 6 7")
    )
    source = DirSource(tmp_path)
    reader = EnsiteImporter()
    plan = reader.prepare(source)
    (planned,) = plan.studies[0].maps
    assert planned.scalar_fields == {
        "voltage_bipolar": "voltage_bipolar",
        "voltage_bipolar_2": "voltage_bipolar",
    }
    (issue,) = planned.issues
    assert "second array of this map resolves to voltage_bipolar" in issue
    (study,) = reader.commit(plan, source)
    (epmap,) = study.epmaps
    assert set(epmap.scalar_fields) == set(planned.scalar_fields)
    np.testing.assert_array_equal(epmap.get_field("voltage_bipolar").values, [0.2, 0.4, 1.6])
    np.testing.assert_array_equal(epmap.get_field("voltage_bipolar_2").values, [5, 6, 7])


def test_an_unlisted_label_cannot_contradict_the_name_and_is_kept_in_the_source(tmp_path):
    (tmp_path / "Contact_Mapping_Model_X-uni.xml").write_text(dif("DxL map Something Else"))
    source = DirSource(tmp_path)
    reader = EnsiteImporter()
    plan = reader.prepare(source)
    (planned,) = plan.studies[0].maps
    assert planned.scalar_fields == {"voltage_unipolar": "voltage_unipolar"}
    assert planned.issues == []
    (study,) = reader.commit(plan, source)
    source_text = study.epmaps[0].get_field("voltage_unipolar").source
    assert "DxL map Something Else (label not in lexicon)" in source_text
    assert source_text.endswith(f"kind from {TYPED_BY_NAME}]")


def test_a_geometry_only_file_adds_no_field_to_the_plan(tmp_path):
    bare = dif(None)
    start, end = bare.index("<Map_data"), bare.index("</Map_data>") + len("</Map_data>")
    (tmp_path / "Contact_Mapping_Model.xml").write_text(bare[:start] + bare[end:])
    source = DirSource(tmp_path)
    reader = EnsiteImporter()
    plan = reader.prepare(source)
    (planned,) = plan.studies[0].maps
    assert planned.scalar_fields == {} and planned.issues == []
    (study,) = reader.commit(plan, source)
    assert study.epmaps[0].scalar_fields == {}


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
