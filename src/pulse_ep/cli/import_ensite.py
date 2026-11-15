"""Import an Abbott EnSite X export into the pulse-ep database.

Runs the prepare -> commit -> persist pipeline for an export folder or ZIP:

    pulse-ep-import-ensite --input /path/to/export            # folder or .zip
    pulse-ep-import-ensite --input ... --dry-run              # show the plan only
    pulse-ep-import-ensite --input ... --clear                # reimport if present
    pulse-ep-import-ensite --input ... --waveforms --store-dir /var/pulse/waveforms

Idempotent by study identity (the export GUID): an already-imported study is
skipped unless ``--clear`` is given.

A study and its signals are stored together or not at all: if the signal stage
fails — in the reader, the signal store or the database — the study's rows are
rolled back and the signal files written so far are removed, so no file is
left without a row and no study without the signals that were asked for.
``--clear`` removes the stored study first, with its signal files when
``--store-dir`` names the store they are in.
"""

from __future__ import annotations

import argparse

from pulse_ep.core.importers.ensite import EnsiteImporter
from pulse_ep.core.importers.plan import ImportPlan
from pulse_ep.core.importers.source import source_for


def _print_plan(plan: ImportPlan) -> None:
    for sp in plan.studies:
        print(f"study {sp.study_name}  (vendor={sp.vendor})")
        for m in sp.maps:
            issues = f"  issues={m.issues}" if m.issues else ""
            print(
                f"  map {m.map_name}  verts={m.n_vertices}  "
                f"fields={list(m.scalar_fields)}  point-files={len(m.points_files)}{issues}"
            )
        wf = sp.waveforms
        print(
            f"  waveforms: {len(wf.files)} files ~{wf.estimated_bytes / 1e6:.1f} MB "
            f"(include={wf.include})"
        )
    # Plan-level issues say what an export cannot deliver — an export with no
    # geometry, say. Printing only per-map issues hid exactly the case where
    # there are no maps to hang them on.
    for issue in plan.issues:
        print(f"  ! {issue}")


def _delete_study(session, study_model) -> list[str]:
    """Remove a study and its maps / attributes / measurement points.

    Returns the store uris its signal rows pointed at. The rows are gone when
    this returns; their files are the caller's to remove, since only it knows
    the store.
    """
    from pulse_ep.core.models import (
        EPMapAttributes,
        EPMapModel,
        EPMapPoint,
        MeasurementPointModel,
        PlacedPointModel,
        WaveformModel,
    )

    map_ids = [e.id for e in session.query(EPMapModel).filter_by(study_id=study_model.id).all()]
    stored = [
        uri
        for (uri,) in session.query(WaveformModel.data_uri)
        .filter_by(study_id=study_model.id)
        .distinct()
    ]
    session.query(WaveformModel).filter_by(study_id=study_model.id).delete(
        synchronize_session=False
    )
    if map_ids:
        session.query(EPMapPoint).filter(EPMapPoint.map_id.in_(map_ids)).delete(
            synchronize_session=False
        )
        session.query(MeasurementPointModel).filter(
            MeasurementPointModel.map_id.in_(map_ids)
        ).delete(synchronize_session=False)
        session.query(EPMapAttributes).filter(EPMapAttributes.map_id.in_(map_ids)).delete(
            synchronize_session=False
        )
        session.query(EPMapModel).filter(EPMapModel.id.in_(map_ids)).delete(
            synchronize_session=False
        )
    session.query(PlacedPointModel).filter_by(study_id=study_model.id).delete(
        synchronize_session=False
    )
    session.delete(study_model)
    session.commit()
    # A window another study's rows still point at is not this study's to remove.
    shared: set[str] = set()
    for start in range(0, len(stored), 500):
        chunk = stored[start : start + 500]
        shared.update(
            uri
            for (uri,) in session.query(WaveformModel.data_uri).filter(
                WaveformModel.data_uri.in_(chunk)
            )
        )
    return [uri for uri in stored if uri not in shared]


def import_ensite(
    path: str,
    clear: bool = False,
    waveforms: bool = False,
    store_dir: str | None = None,
    dry_run: bool = False,
) -> list[int]:
    from pulse_ep.core.database import get_db_session
    from pulse_ep.core.models import (
        StudyModel,
        discard_stored_waveforms,
        ingest_waveforms,
        persist_study,
        study_map_ids,
    )
    from pulse_ep.core.waveform import FilesystemStore

    if waveforms and not store_dir:
        raise ValueError("--waveforms requires --store-dir for Parquet signal storage")

    source = source_for(path)
    importer = EnsiteImporter()
    plan = importer.prepare(source)
    if waveforms:
        for sp in plan.studies:
            sp.waveforms.include = True

    _print_plan(plan)
    if dry_run:
        print("dry-run: nothing written")
        return []

    studies = importer.commit(plan, source)
    # The store is also needed without --waveforms: a study cleared for
    # reimport may have signal files in it.
    store = FilesystemStore(store_dir) if store_dir else None

    imported: list[int] = []
    with get_db_session() as session:
        for study, sp in zip(studies, plan.studies):  # noqa: B905
            existing = StudyModel.find_by_name(study.name, session)
            if existing is not None:
                if not clear:
                    print(f"skip existing study {study.name} (use --clear to reimport)")
                    continue
                stale = _delete_study(session, existing)
                if stale and store is not None:
                    removed = discard_stored_waveforms(store, stale)
                    print(
                        f"  cleared {removed} of {len(stale)} stored signal files of {study.name}"
                    )
                elif stale:
                    print(
                        f"  ! {len(stale)} signal files of the cleared study stay in the store "
                        "they were written to (no --store-dir given); nothing refers to them now"
                    )

            # The study and its signals become permanent together. The windows
            # are files, which a rollback does not undo, so every file this
            # study created is recorded and removed if the commit never happens.
            created: list[str] = []
            want_signals = waveforms and store is not None and sp.waveforms.include
            try:
                study_model = persist_study(session, study, commit=False)
                study_id = study_model.id
                rows = []
                if want_signals:
                    # A DxL signal row belongs to a point of one map; the ids
                    # exist once the study is flushed.
                    map_ids = study_map_ids(session, study_id)
                    rows = ingest_waveforms(
                        ImportPlan(studies=[sp]),
                        source,
                        store,
                        study_id=study_id,
                        map_ids=map_ids,
                        created=created,
                    )
                    session.add_all(rows)
                # Counted before the commit: afterwards every row is expired,
                # and reading an attribute would fetch it again, row by row.
                n_rows = len(rows)
                linked = sum(1 for row in rows if row.map_id is not None)
                session.commit()
            except BaseException:
                session.rollback()
                removed = discard_stored_waveforms(store, created) if store is not None else 0
                print(
                    f"import of {study.name} failed: nothing of this study was stored"
                    + (f"; {removed} signal files written so far were removed" if removed else "")
                )
                raise

            n_points = sum(len(getattr(e, "measurement_points", None) or []) for e in study.epmaps)
            print(f"imported {study.name}: {len(study.epmaps)} maps, {n_points} points")
            if want_signals:
                print(
                    f"  + {n_rows} waveforms -> {store_dir} "
                    f"({linked} linked to a map, {n_rows - linked} to the study)"
                )

            imported.append(study_id)
    return imported


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="pulse-ep-import-ensite", description="Import an Abbott EnSite X export."
    )
    p.add_argument("--input", "-i", required=True, help="Path to an export folder or ZIP.")
    p.add_argument("--clear", action="store_true", help="Reimport if the study already exists.")
    p.add_argument("--waveforms", action="store_true", help="Also import waveforms (opt-in).")
    p.add_argument("--store-dir", help="WaveformStore root directory (used with --waveforms).")
    p.add_argument("--dry-run", action="store_true", help="Show the import plan; write nothing.")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.waveforms and not args.store_dir:
        parser.error("--waveforms requires --store-dir")
    import_ensite(
        args.input,
        clear=args.clear,
        waveforms=args.waveforms,
        store_dir=args.store_dir,
        dry_run=args.dry_run,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
