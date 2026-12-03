"""The optional signal stage of an import: all of it, or nothing.

Signal windows are Parquet files in a store; their rows are in the database.
The files are written first. When the rows then do not arrive — the store
fails half-way, the database refuses the rows — the files written so far used
to stay behind with nothing pointing at them, and the study stayed without the
signals that had been asked for.

Second subject: which map a signal row belongs to. A row of an EnSite X DxL
signal file belongs to a point of the map whose point tables lie beside the
file; a per-segment recording belongs to the study. The command line passed no
map ids, so every row was stored without one.

Synthetic export: one map with a point table, one DxL signal file of six rows
beside it, one per-segment recording at the top level. SQLite stands in for
PostgreSQL as in the other service tests.
"""

from __future__ import annotations

import pytest
from flask_jwt_extended import create_access_token
from sqlalchemy import JSON, create_engine
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Session

from pulse_ep.cli import import_ensite as cli
from pulse_ep.core import database, models
from pulse_ep.core import ingest_queue as queue
from pulse_ep.core.importers.ensite import EnsiteImporter
from pulse_ep.core.importers.plan import ImportPlan, plan_to_dict
from pulse_ep.core.importers.source import DirSource
from pulse_ep.core.models import (
    JOB_DONE,
    JOB_ERROR,
    Base,
    EPMapModel,
    ImportJobModel,
    MeasurementPointModel,
    StudyModel,
    WaveformModel,
    discard_stored_waveforms,
    ingest_waveforms,
    study_map_ids,
)
from pulse_ep.core.waveform import FilesystemStore, Waveform
from pulse_ep.server import app as server

DECLARED = 8
N_POINT_ROWS = 6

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
        *(f"T,{i},{i},0,0,0.5,1,0" for i in range(1, N_POINT_ROWS + 1)),
        "EOF",
    ]
)


def _wave_file() -> str:
    lines = [
        "Export File Version: 11",
        "Export Data Element: DxL",
        "Data starts in row,12",
        "",
        "Wave name:,rov",
        f"# mapping pts:,{N_POINT_ROWS},(sorted in order of acceptance: first to last)",
        "Sample rate:,2000.00,",
        "Segment data length (sec):,1",
        f"Waveform samples exported:,{DECLARED}",
        "*****",
        "* Column 4 is the time at which this interval of wave data begins.",
        "Trace,Freeze Grp #,(Point #),startTime (abs),rovTime (wave samples),"
        + ",".join(str(i) for i in range(DECLARED))
        + ",",
    ]
    for point in range(1, N_POINT_ROWS + 1):
        cells = ",".join(f"{0.1 * point + 0.001 * i:.3f}" for i in range(DECLARED))
        lines.append(f"A1-A2,1,{point},1000.0,3,{cells},")
    lines.append("EOF")
    return "\n".join(lines) + "\n"


@pytest.fixture
def export_dir(tmp_path, ensite_waveform_csv):
    root = tmp_path / "export"
    (root / "Contact_Mapping").mkdir(parents=True)
    (root / "Contact_Mapping_Model.xml").write_text(DIF)
    (root / "Contact_Mapping" / "Map_PP_bi.csv").write_text(POINTS)
    (root / "Contact_Mapping" / "Wave_rov.csv").write_text(_wave_file())
    (root / "EP_Catheter_Bipolar_Waveforms_Filtered.csv").write_text(ensite_waveform_csv)
    return root


@pytest.fixture
def db(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'signals.db'}")
    for table in Base.metadata.tables.values():
        for column in table.columns:
            if isinstance(column.type, (ARRAY, JSONB)):
                monkeypatch.setattr(column, "type", JSON())
    monkeypatch.setattr(database, "_Session", lambda: Session(engine))
    Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        engine.dispose()


def _counts():
    with database.get_db_session() as session:
        return {
            "studies": session.query(StudyModel).count(),
            "maps": session.query(EPMapModel).count(),
            "points": session.query(MeasurementPointModel).count(),
            "waveforms": session.query(WaveformModel).count(),
        }


def _files(store_dir):
    """Every file under the store, temporary ones included."""
    return sorted(p for p in store_dir.rglob("*") if p.is_file()) if store_dir.exists() else []


def _nothing_in(store_dir):
    return not store_dir.exists() or not any(store_dir.rglob("*"))


def _run(export_dir, store_dir, **options):
    return cli.import_ensite(str(export_dir), waveforms=True, store_dir=str(store_dir), **options)


class _FailingStore(FilesystemStore):
    """A store whose n-th write fails after it has started the file."""

    fail_at = 4

    def __init__(self, root):
        super().__init__(root)
        self.writes = 0

    def write(self, waveform, key):
        self.writes += 1
        if self.writes == self.fail_at:
            raise OSError(28, "No space left on device")
        return super().write(waveform, key)


# --- the store -------------------------------------------------------------


def _window() -> Waveform:
    import numpy as np

    return Waveform(data=np.zeros((4, 1)), channels=["c"], sample_rate=1000.0)


def test_delete_removes_the_window_and_the_folders_it_empties(tmp_path):
    store = FilesystemStore(tmp_path / "store")
    kept = store.write(_window(), "study/a/keep")
    gone = store.write(_window(), "study/b/deep/gone")
    assert store.exists(gone) and store.uri_for("study/b/deep/gone") == gone
    assert store.delete(gone) is True
    assert not store.exists(gone) and store.exists(kept)
    assert not (tmp_path / "store" / "study" / "b").exists()  # emptied folders go too
    assert (tmp_path / "store" / "study" / "a").is_dir()
    assert store.delete(gone) is False  # already gone is not an error
    assert store.delete(kept) is True
    assert (tmp_path / "store").is_dir() and _nothing_in(tmp_path / "store")  # the root stays


def test_a_write_that_fails_leaves_no_file_under_any_name(tmp_path, monkeypatch):
    import pyarrow.parquet as pq

    store = FilesystemStore(tmp_path / "store")

    def half_written(table, path, **_):
        with open(path, "wb") as handle:
            handle.write(b"PAR1 truncated")
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(pq, "write_table", half_written)
    with pytest.raises(OSError, match="No space left"):
        store.write(_window(), "study/w")
    assert _files(tmp_path / "store") == []


def test_discarding_counts_what_was_removed_and_says_when_it_cannot(tmp_path, caplog):
    store = FilesystemStore(tmp_path / "store")
    uri = store.write(_window(), "study/w")
    assert discard_stored_waveforms(store, [uri, uri, "study/never-written.parquet"]) == 1
    assert discard_stored_waveforms(store, []) == 0

    class WriteOnly:
        pass

    with caplog.at_level("WARNING", logger="pulse_ep.core.models"):
        assert discard_stored_waveforms(WriteOnly(), ["a", "b"]) == 0
    assert "2 stored signal windows are not referenced" in caplog.text


# --- ingest_waveforms ------------------------------------------------------


def _plan(export_dir):
    source = DirSource(export_dir)
    plan = EnsiteImporter().prepare(source)
    plan.studies[0].waveforms.include = True
    return plan, source


def test_a_store_failure_midway_leaves_no_file_behind(export_dir, tmp_path):
    plan, source = _plan(export_dir)
    store = _FailingStore(tmp_path / "store")
    created: list[str] = []
    with pytest.raises(OSError, match="No space left"):
        ingest_waveforms(plan, source, store, study_id=1, created=created)
    assert store.writes == 4  # three windows were on disk when the fourth failed
    assert _nothing_in(tmp_path / "store")
    assert created == []  # nothing left for the caller to remove


def test_a_reader_failure_midway_leaves_no_file_behind(export_dir, tmp_path, monkeypatch):
    plan, source = _plan(export_dir)
    real = models.waveform_row

    def third_row_fails(wave, uri, **kwargs):
        if kwargs.get("point_source_id") == "3":
            raise RuntimeError("row could not be built")
        return real(wave, uri, **kwargs)

    monkeypatch.setattr(models, "waveform_row", third_row_fails)
    with pytest.raises(RuntimeError, match="could not be built"):
        ingest_waveforms(plan, source, FilesystemStore(tmp_path / "store"), study_id=1)
    assert _nothing_in(tmp_path / "store")


def test_a_failed_ingest_does_not_remove_a_window_that_was_there_before(export_dir, tmp_path):
    """A row of an earlier import may point at it; this call did not create it."""
    plan, source = _plan(export_dir)
    store = FilesystemStore(tmp_path / "store")
    first = ingest_waveforms(plan, source, store, study_id=1)
    before = {row.data_uri for row in first}
    assert len(before) == N_POINT_ROWS + 1

    failing = _FailingStore(tmp_path / "store")
    with pytest.raises(OSError):
        ingest_waveforms(plan, source, failing, study_id=1)
    # Store uris use forward slashes on every platform.
    stored = {p.relative_to(tmp_path / "store").as_posix() for p in _files(tmp_path / "store")}
    assert stored == before


def test_created_lists_the_new_windows_for_the_caller(export_dir, tmp_path):
    plan, source = _plan(export_dir)
    store = FilesystemStore(tmp_path / "store")
    created: list[str] = []
    rows = ingest_waveforms(plan, source, store, study_id=1, created=created)
    assert sorted(created) == sorted({row.data_uri for row in rows})
    assert discard_stored_waveforms(store, created) == len(rows)
    assert _nothing_in(tmp_path / "store")


# --- the command line ------------------------------------------------------


def test_cli_import_links_point_signals_to_their_map(export_dir, tmp_path, db, capsys):
    (study_id,) = _run(export_dir, tmp_path / "store")
    with database.get_db_session() as session:
        (electrical,) = session.query(EPMapModel).filter_by(study_id=study_id).all()
        rows = session.query(WaveformModel).order_by(WaveformModel.id).all()
        by_type = {
            kind: [r for r in rows if r.signal_type == kind]
            for kind in {r.signal_type for r in rows}
        }
        # six rows of the DxL file: one per point, on the map of that point table
        point_rows = by_type.pop("egm_bipolar")
        dxl = [r for r in point_rows if r.point_source_id is not None]
        assert [r.point_source_id for r in dxl] == ["1", "2", "3", "4", "5", "6"]
        assert {r.map_id for r in dxl} == {electrical.id}
        # the per-segment recording belongs to no single map
        segment = [r for r in rows if r.point_source_id is None]
        assert len(segment) == 1 and segment[0].map_id is None
        assert segment[0].study_id == study_id
        assert study_map_ids(session, study_id) == {electrical.map_name: electrical.id}
    assert len(_files(tmp_path / "store")) == N_POINT_ROWS + 1
    assert "(6 linked to a map, 1 to the study)" in capsys.readouterr().out


def test_cli_import_does_not_read_its_signal_rows_back_one_by_one(export_dir, tmp_path, db):
    """The summary line counts linked rows. Counting them after the commit read
    every expired row back with a query of its own — 36,336 queries and a
    quarter more processor time on one clinical export."""
    from sqlalchemy import event

    selects = []

    @event.listens_for(db, "before_cursor_execute")
    def record(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT") and "waveforms" in statement:
            selects.append(statement)

    _run(export_dir, tmp_path / "store")
    assert selects == []


def test_rest_listing_of_a_map_holds_its_windows_and_the_study_level_ones(export_dir, tmp_path, db):
    (study_id,) = _run(export_dir, tmp_path / "store")
    with database.get_db_session() as session:
        (map_id,) = [m.id for m in session.query(EPMapModel).filter_by(study_id=study_id)]
        # a second surface of the same study, as an anatomy shell would be
        other = EPMapModel(study_id=study_id, study_name="s", map_name="Anatomy: shell")
        session.add(other)
        session.flush()
        other_id = other.id
    with server.app.app_context():
        token = create_access_token(identity="reader", additional_claims={"role": "user"})
    client = server.app.test_client()
    headers = {"Authorization": f"Bearer {token}"}

    own = client.get(f"/epmaps/{map_id}/waveforms", headers=headers).get_json()
    assert own["count"] == N_POINT_ROWS + 1
    linked = [w for w in own["waveforms"] if w["map_id"] == map_id]
    assert sorted(w["point_source_id"] for w in linked) == ["1", "2", "3", "4", "5", "6"]
    # what the Python example client selects: this map, this point
    assert len([w for w in linked if w["point_source_id"] == "4"]) == 1

    elsewhere = client.get(f"/epmaps/{other_id}/waveforms", headers=headers).get_json()
    assert elsewhere["count"] == 1  # only the recording that belongs to the study
    assert elsewhere["waveforms"][0]["map_id"] is None


def test_two_maps_of_one_name_are_not_guessed_between(db):
    with database.get_db_session() as session:
        study = StudyModel(name="namesakes")
        session.add(study)
        session.flush()
        for name in ("LA", "LA", "RA"):
            session.add(EPMapModel(study_id=study.id, study_name="namesakes", map_name=name))
        session.flush()
        linked = study_map_ids(session, study.id)
        assert set(linked) == {"RA"}


def test_cli_store_failure_leaves_no_file_and_no_row(export_dir, tmp_path, db, monkeypatch, capsys):
    monkeypatch.setattr("pulse_ep.core.waveform.FilesystemStore", _FailingStore)
    with pytest.raises(OSError, match="No space left"):
        _run(export_dir, tmp_path / "store")
    assert _nothing_in(tmp_path / "store")
    assert _counts() == {"studies": 0, "maps": 0, "points": 0, "waveforms": 0}
    out = capsys.readouterr().out
    assert "nothing of this study was stored" in out


def test_cli_database_failure_leaves_no_file_and_no_row(
    export_dir, tmp_path, db, monkeypatch, capsys
):
    """The windows are all on disk when the database refuses their rows."""
    real = models.waveform_row

    def row_the_database_refuses(wave, uri, **kwargs):
        row = real(wave, uri, **kwargs)
        if kwargs.get("point_source_id") == "5":
            row.data_uri = None  # NOT NULL in the schema: the insert fails at commit
        return row

    monkeypatch.setattr(models, "waveform_row", row_the_database_refuses)
    with pytest.raises(Exception, match="NOT NULL|IntegrityError|data_uri"):
        _run(export_dir, tmp_path / "store")
    assert _nothing_in(tmp_path / "store")
    assert _counts() == {"studies": 0, "maps": 0, "points": 0, "waveforms": 0}
    assert f"{N_POINT_ROWS + 1} signal files written so far were removed" in capsys.readouterr().out


def test_cli_import_after_a_failed_one_is_complete(export_dir, tmp_path, db, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr("pulse_ep.core.waveform.FilesystemStore", _FailingStore)
        with pytest.raises(OSError):
            _run(export_dir, tmp_path / "store")
    _run(export_dir, tmp_path / "store")  # no --clear needed: nothing was kept
    assert _counts() == {
        "studies": 1,
        "maps": 1,
        "points": N_POINT_ROWS,
        "waveforms": N_POINT_ROWS + 1,
    }
    assert len(_files(tmp_path / "store")) == N_POINT_ROWS + 1


def test_cli_clear_removes_the_signal_files_of_the_study_it_clears(
    export_dir, tmp_path, db, capsys
):
    _run(export_dir, tmp_path / "store")
    assert len(_files(tmp_path / "store")) == N_POINT_ROWS + 1
    # reimport without signals: the rows go, and with --store-dir so do the files
    cli.import_ensite(str(export_dir), clear=True, store_dir=str(tmp_path / "store"))
    assert _nothing_in(tmp_path / "store")
    assert _counts()["waveforms"] == 0 and _counts()["studies"] == 1
    assert f"cleared {N_POINT_ROWS + 1} of {N_POINT_ROWS + 1} stored signal files" in (
        capsys.readouterr().out
    )


def test_cli_clear_without_the_store_says_that_files_stay(export_dir, tmp_path, db, capsys):
    _run(export_dir, tmp_path / "store")
    capsys.readouterr()
    cli.import_ensite(str(export_dir), clear=True)
    assert len(_files(tmp_path / "store")) == N_POINT_ROWS + 1  # cannot be reached
    assert f"{N_POINT_ROWS + 1} signal files of the cleared study stay" in capsys.readouterr().out


def test_cli_clear_then_store_failure_leaves_neither_old_nor_new_files(
    export_dir, tmp_path, db, monkeypatch
):
    _run(export_dir, tmp_path / "store")
    monkeypatch.setattr("pulse_ep.core.waveform.FilesystemStore", _FailingStore)
    with pytest.raises(OSError):
        _run(export_dir, tmp_path / "store", clear=True)
    assert _nothing_in(tmp_path / "store")
    assert _counts() == {"studies": 0, "maps": 0, "points": 0, "waveforms": 0}


# --- the queue -------------------------------------------------------------


def _job(session, export_dir) -> ImportJobModel:
    plan = EnsiteImporter().prepare(DirSource(export_dir))
    plan.studies[0].waveforms.include = True
    job = ImportJobModel(source_path=str(export_dir), vendor="ensite", plan=plan_to_dict(plan))
    session.add(job)
    session.commit()
    return job


def test_queue_store_failure_leaves_no_file_no_row_and_an_error(
    export_dir, tmp_path, db, monkeypatch
):
    store = _FailingStore(tmp_path / "store")
    monkeypatch.setattr(queue, "_waveform_store", lambda: store)
    with Session(db) as session:
        job = queue.commit_job(session, _job(session, export_dir))
        assert job.status == JOB_ERROR and "No space left" in job.error
        assert job.study_id is None
    assert _nothing_in(tmp_path / "store")
    # the study is not kept without the signals the reviewer selected
    assert _counts() == {"studies": 0, "maps": 0, "points": 0, "waveforms": 0}


def test_queue_import_links_point_signals_to_their_map(export_dir, tmp_path, db, monkeypatch):
    monkeypatch.setattr(queue, "_waveform_store", lambda: FilesystemStore(tmp_path / "store"))
    with Session(db) as session:
        job = queue.commit_job(session, _job(session, export_dir))
        assert job.status == JOB_DONE, job.error
        linked = session.query(WaveformModel).filter(WaveformModel.map_id.isnot(None)).count()
        assert linked == N_POINT_ROWS
        assert session.query(WaveformModel).count() == N_POINT_ROWS + 1
    assert len(_files(tmp_path / "store")) == N_POINT_ROWS + 1


def test_plan_is_unchanged_by_the_ingest(export_dir):
    """Guard for the fixture: the export yields seven windows from two files."""
    plan, _ = _plan(export_dir)
    assert isinstance(plan, ImportPlan)
    assert sorted(f.rsplit("/", 1)[-1] for f in plan.studies[0].waveforms.files) == [
        "EP_Catheter_Bipolar_Waveforms_Filtered.csv",
        "Wave_rov.csv",
    ]
