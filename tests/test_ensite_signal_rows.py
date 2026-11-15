"""DxL signal files whose rows are shorter than the file declares.

Shape of a clinical 6.0.0.683129 export (DxL file version 11): every
``Wave_*.csv`` declares one sample count, and the rows of one freeze group
hold fewer cells on most of their traces — the last samples are absent, the
first is still the sample at ``startTime (abs)``. Rows end with a separator.
Numbers and names here are synthetic.
"""

import io
import logging

import numpy as np
import pytest

from pulse_ep.core.importers.ensite import EnsiteImporter, check_waveform_files, iter_waveforms
from pulse_ep.core.importers.ensite_signal import (
    DXL_SIGNAL_ROLES,
    DxlSignalReport,
    check_dxl_signal_file,
    count_dxl_signal_rows,
    dxl_signal_role,
    iter_dxl_waveforms,
)
from pulse_ep.core.importers.plan import ImportPlan
from pulse_ep.core.importers.source import DirSource
from pulse_ep.core.models import ingest_waveforms
from pulse_ep.core.waveform import FilesystemStore

DECLARED = 8
RATE = 2000.0


def wave_file(rows, wave_name="rov", declared=DECLARED, rate="2000.00"):
    """A DxL signal file. ``rows``: ``(trace, group, point, start, tick, samples)``."""
    lines = [
        "Export File Version: 11",
        "Export Data Element: DxL",
        "Data starts in row,12",
        "",
        f"Wave name:,{wave_name}",
        f"# mapping pts:,{len(rows)},(sorted in order of acceptance: first to last)",
        f"Sample rate:,{rate},",
        "Segment data length (sec):,1",
        f"Waveform samples exported:,{declared}",
        "*****",
        "* Column 4 is the time at which this interval of wave data begins.",
        "Trace,Freeze Grp #,(Point #),startTime (abs),rovTime (wave samples),"
        + ",".join(str(i) for i in range(declared))
        + ",",
    ]
    for trace, group, point, start, tick, samples in rows:
        cells = ",".join(s if isinstance(s, str) else f"{s:.3f}" for s in samples)
        lines.append(f"{trace},{group},{point},{start},{tick},{cells},")
    lines.append("EOF")
    return "\n".join(lines) + "\n"


def ramp(start, n=DECLARED):
    return [start + 0.001 * i for i in range(n)]


#: Six points in two freeze groups. Group 2 was exported 3 samples short on two
#: of its three traces; the third trace has all eight.
ROWS = [
    ("A1-A2", 1, 1, 1000.0, 3, ramp(0.1)),
    ("B1-B2", 1, 2, 1000.0, 4, ramp(0.2)),
    ("C1-C2", 1, 3, 1000.0, 5, ramp(0.3)),
    ("A1-A2", 2, 4, 1000.5, 3, ramp(0.4, 5)),
    ("B1-B2", 2, 5, 1000.5, 6, ramp(0.5, 5)),  # tick lies in the missing part
    ("C1-C2", 2, 6, 1000.5, 5, ramp(0.6)),
]
FILE = wave_file(ROWS)

DIF = """<?xml version="1.0" encoding="UTF-8"?>
<DIF><DIFHeader><Version>SJM_DIF_5.0</Version></DIFHeader><DIFBody><Volumes number="1">
<Volume name="Surface1" color="">
<Vertices number="3">0 0 0 10 0 0 0 10 0</Vertices>
<!-- Data values at each vertex of DxL map P-P Voltage (bi) -->
<Map_data number="3">0.2 0.4 1.6</Map_data>
<Map_status number="3">0 0 0</Map_status>
<Polygons number="1">1 2 3</Polygons>
</Volume></Volumes></DIFBody></DIF>"""

POINTS = "\n".join(
    [
        "Export Data Element: DxL",
        "Data starts in row,6",
        "Map name:,Model\tMAP",
        "Map type:,PP_bi",
        "*",
        "Rov trace,(Point #),surface x,surface y,surface z,P-P,P-P valid,adjTime (ms)",
        *(f"T,{i},{i},0,0,0.5,1,0" for i in range(1, 7)),
        "EOF",
    ]
)


def export(tmp_path, **signal_files):
    """A map with a point table and the given signal files beside it."""
    (tmp_path / "Contact_Mapping").mkdir(parents=True)
    (tmp_path / "Contact_Mapping_Model.xml").write_text(DIF)
    (tmp_path / "Contact_Mapping" / "Map_PP_bi.csv").write_text(POINTS)
    for stem, text in signal_files.items():
        folder = tmp_path if stem.startswith("ECG") else tmp_path / "Contact_Mapping"
        (folder / f"{stem}.csv").write_text(text)
    return DirSource(tmp_path)


# --- one file -------------------------------------------------------------


def test_a_short_row_is_imported_with_the_samples_it_has_and_counted():
    report = DxlSignalReport()
    rows = list(iter_dxl_waveforms(FILE, "Contact_Mapping/Wave_rov.csv", report))
    assert [number for number, _, _ in rows] == [1, 2, 3, 4, 5, 6]
    assert [len(wave.data) for _, wave, _ in rows] == [8, 8, 8, 5, 5, 8]
    assert (report.rows, report.imported, report.declared_samples) == (6, 6, DECLARED)
    assert report.short_rows == {5: 2} and report.skipped == {}

    _, short, point_id = rows[3]
    assert point_id == "4"
    # the samples the row holds, in order, starting at the row's start time
    np.testing.assert_allclose(short.data[:, 0], ramp(0.4, 5))
    np.testing.assert_allclose(short.time, np.arange(5) / RATE)
    assert short.meta["start_time"] == 1000.5
    assert short.meta["samples_declared"] == DECLARED
    assert short.meta["samples_missing_at_end"] == 3
    assert np.isfinite(short.data).all()  # nothing padded, nothing invented

    _, full, _ = rows[0]
    assert "samples_declared" not in full.meta and "samples_missing_at_end" not in full.meta


def test_an_annotation_in_the_missing_part_of_a_row_is_not_kept():
    rows = list(iter_dxl_waveforms(FILE, "Wave_rov.csv", DxlSignalReport()))
    assert rows[3][1].meta["map_sample_zero_based"] == 3  # inside the 5 samples
    assert "map_sample_zero_based" not in rows[4][1].meta  # tick 6 of a 5-sample row
    assert rows[5][1].meta["map_sample_zero_based"] == 5


def test_the_report_says_how_many_rows_were_short():
    report = DxlSignalReport()
    list(iter_dxl_waveforms(FILE, "Contact_Mapping/Wave_rov.csv", report))
    assert report.message() == (
        "Wave_rov.csv: 2 of 6 rows hold fewer samples than the 8 declared (2 with 5); "
        "such a row is imported with the samples it has"
    )
    complete = DxlSignalReport()
    list(iter_dxl_waveforms(wave_file(ROWS[:3]), "Wave_rov.csv", complete))
    assert complete.message() is None


def test_without_a_report_a_short_row_still_raises():
    # Nobody would be told the count, so the refusal stands — and it names the
    # row, what the row holds, and the argument that turns it into a count.
    with pytest.raises(ValueError) as refused:
        list(iter_dxl_waveforms(FILE, "Wave_rov.csv"))
    assert str(refused.value) == (
        "Wave_rov.csv: truncated signal row 4 (5 of 8 declared samples); "
        "pass report=DxlSignalReport() to import such rows and count them"
    )


def test_rows_that_cannot_be_read_are_counted_and_left_out():
    rows = [
        ROWS[0],
        ("B1-B2", 1, 2, 1000.0, 4, ["0.1", "abc", "0.3"]),  # not a number
        ("C1-C2", 1, 3, 1000.0, 5, []),  # no sample at all
        ("D1-D2", 1, 4, "n/a", 5, ramp(0.2)),  # no start time
        ROWS[5],
    ]
    text = wave_file(rows)
    report = DxlSignalReport()
    kept = list(iter_dxl_waveforms(text, "Wave_rov.csv", report))
    assert [number for number, _, _ in kept] == [1, 5]  # numbers are file rows, not a count
    assert (report.rows, report.imported) == (5, 2)
    assert report.skipped == {"with a cell that is not a number": 2, "without samples": 1}
    assert "3 of 5 rows not imported" in report.message()
    with pytest.raises(ValueError, match="signal row 2"):
        list(iter_dxl_waveforms(text, "Wave_rov.csv"))


def test_an_empty_cell_inside_a_row_is_a_missing_sample_not_a_shorter_row():
    samples = [0.1, 0.2, "", 0.4, 0.5, 0.6, 0.7, 0.8]
    report = DxlSignalReport()
    ((_, wave, _),) = iter_dxl_waveforms(
        wave_file([("A1-A2", 1, 1, 1000.0, 3, samples)]), "Wave_rov.csv", report
    )
    assert len(wave.data) == DECLARED and report.short_rows == {}
    assert np.isnan(wave.data[2, 0]) and np.isfinite(np.delete(wave.data[:, 0], 2)).all()


def test_bytes_text_and_a_stream_read_the_same():
    def lengths(data):
        return [
            len(w.data) for _, w, _ in iter_dxl_waveforms(data, "Wave_rov.csv", DxlSignalReport())
        ]

    assert lengths(FILE) == lengths(FILE.encode()) == lengths(io.BytesIO(FILE.encode()))


def test_the_row_count_agrees_with_the_reader_without_converting_a_sample():
    read = DxlSignalReport()
    list(iter_dxl_waveforms(FILE, "Wave_rov.csv", read))
    counted = count_dxl_signal_rows(io.BytesIO(FILE.encode()), "Wave_rov.csv")
    assert (counted.rows, counted.imported, counted.short_rows) == (6, 6, {5: 2})
    assert counted.message() == read.message()
    none = count_dxl_signal_rows(wave_file([], declared=0), "Wave_refs2.csv")
    assert (none.declared_samples, none.rows, none.message()) == (0, 0, None)


@pytest.mark.parametrize(
    ("text", "error"),
    [
        (FILE.replace("Sample rate:,2000.00,", "Sample rate:,0,"), "sample rate"),
        (FILE.replace("Trace,Freeze", "Tracing,Freeze"), "no DxL Trace header"),
        (FILE.replace(",0,1,2,3,", ",0,1,3,4,"), "non-contiguous"),
        (FILE.replace("exported:,8", "exported:,9"), "differs from declared"),
    ],
)
def test_a_file_that_cannot_be_read_is_refused_from_its_header(text, error):
    with pytest.raises(ValueError, match=error):
        check_dxl_signal_file(io.BytesIO(text.encode()), "Wave_rov.csv")
    with pytest.raises(ValueError, match=error):
        next(iter_dxl_waveforms(text, "Wave_rov.csv", DxlSignalReport()))


# --- roles ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("stem", "role"),
    [
        ("Wave_rov", "bipolar"),
        ("Wave_bi_along", "bipolar_along"),
        ("Wave_bi_across", "bipolar_across"),
        ("Wave_uni_corner", "unipolar_corner"),
        ("Wave_uni_along", "unipolar_along"),
        ("Wave_uni_across", "unipolar_across"),
        ("Wave_refs", "reference"),
        ("Wave_refs2", "reference_2"),
        ("Wave_something_new", "unknown"),
    ],
)
def test_signal_files_of_an_omnipolar_export_have_the_roles_the_export_gives_them(stem, role):
    assert dxl_signal_role(f"Contact_Mapping/{stem}.csv") == role
    ((_, wave, point_id),) = iter_dxl_waveforms(wave_file(ROWS[:1]), f"x/{stem}.csv")
    assert wave.meta["signal_role"] == role and wave.signal_type == f"egm_{role}"
    assert point_id == (None if role.startswith("reference") else "1")


def test_clique_roles_are_not_folded_into_the_two_openep_unipoles():
    assert not {"unipolar_1", "unipolar_2"} & {
        DXL_SIGNAL_ROLES[f"wave_uni_{part}"] for part in ("corner", "along", "across")
    }


# --- a whole export -------------------------------------------------------


def test_the_plan_states_the_short_rows_before_anything_is_imported(tmp_path):
    source = export(tmp_path, Wave_rov=FILE, Wave_refs=wave_file(ROWS[:1], "refs"))
    plan = EnsiteImporter().prepare(source)
    (planned,) = plan.studies[0].maps
    assert planned.issues == [
        "Wave_rov.csv: 2 of 6 rows hold fewer samples than the 8 declared (2 with 5); "
        "such a row is imported with the samples it has"
    ]
    assert plan.issues == []
    assert plan.studies[0].waveforms.include is False  # still opt-in


def test_signals_are_stored_with_their_own_length_and_the_count_is_logged(tmp_path, caplog):
    source = export(tmp_path / "in", Wave_rov=FILE, Wave_refs2=wave_file([], "refs2", declared=0))
    plan = EnsiteImporter().prepare(source)
    plan.studies[0].waveforms.include = True
    store = FilesystemStore(tmp_path / "store")
    with caplog.at_level(logging.WARNING, logger="pulse_ep.core.importers.ensite"):
        rows = ingest_waveforms(plan, source, store, study_id=1)

    assert [row.n_samples for row in rows] == [8, 8, 8, 5, 5, 8]  # true length per row
    assert [row.point_source_id for row in rows] == ["1", "2", "3", "4", "5", "6"]
    assert {row.signal_type for row in rows} == {"egm_bipolar"}
    assert len(list((tmp_path / "store").rglob("*.parquet"))) == len(rows) == 6
    back = store.read(rows[3].data_uri)
    assert back.data.shape == (5, 1) and back.meta["samples_missing_at_end"] == 3
    np.testing.assert_allclose(back.data[:, 0], ramp(0.4, 5))
    (record,) = [r for r in caplog.records if "fewer samples" in r.getMessage()]
    assert "Wave_rov.csv: 2 of 6 rows" in record.getMessage()


@pytest.mark.parametrize(
    ("stem", "text", "error"),
    [
        # sorted after Wave_rov, whose six windows used to be on disk by then
        ("Wave_uni_distal", FILE.replace("Sample rate:,2000.00,", ""), "sample rate"),
        ("ECG_Waveforms_Raw", "Export Data Element: ECG_Waveforms_Raw\nno matrix\n", "header"),
    ],
    ids=["dxl-without-rate", "table-without-header"],
)
def test_an_unreadable_signal_file_stops_the_import_before_a_window_is_stored(
    tmp_path, stem, text, error
):
    source = export(tmp_path / "in", Wave_rov=FILE, **{stem: text})
    plan = EnsiteImporter().prepare(source)
    study_plan = plan.studies[0]
    assert study_plan.waveforms.files[0].endswith("Wave_rov.csv")  # read first, then the bad one
    study_plan.waveforms.include = True
    store = FilesystemStore(tmp_path / "store")
    with pytest.raises(ValueError, match=error):
        ingest_waveforms(ImportPlan(studies=[study_plan]), source, store, study_id=1)
    assert not (tmp_path / "store").exists() or not any((tmp_path / "store").rglob("*"))
    with pytest.raises(ValueError, match=error):
        check_waveform_files(study_plan, source)
    with pytest.raises(ValueError, match=error):
        next(iter_waveforms(study_plan, source))  # before the first window, not after


def test_the_plan_names_a_signal_file_that_cannot_be_read(tmp_path):
    bad = FILE.replace("Sample rate:,2000.00,", "")
    source = export(tmp_path, Wave_rov=FILE, Wave_uni_distal=bad)
    (planned,) = EnsiteImporter().prepare(source).studies[0].maps
    assert (
        "Wave_uni_distal.csv: not readable as a DxL signal file "
        "(missing/invalid DxL sample rate)" in planned.issues
    )
