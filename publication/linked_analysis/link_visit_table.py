"""Compute an area on every map of a cohort and join it to a table kept elsewhere.

The two synthetic fixtures are imported through the review-and-commit functions
of the import queue. Each map receives a research visit code and a cohort label
as attributes. A second connection then selects the cohort, computes the
0-0.5 mV area of the stored bipolar field on each map with the ``openep`` rule
and no distance mask, and looks up the BMI of the visit in a separate CSV file.
The BMI values are invented; the example shows the join, not an association.

    python link_visit_table.py --database-url postgresql://user@host/empty_db --out result.json

The database must be empty; the script creates the schema in it.
"""

import argparse
import csv
import hashlib
import json
import math
import os
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURES = HERE.parents[1] / "tests" / "fixtures" / "synthetic"
FIELD = "voltage_bipolar"
KEY = "research_visit_code"
COHORT = "synthetic-bmi-area"


def read_csv(path):
    with path.open(newline="", encoding="utf-8") as source:
        return list(csv.DictReader(source))


def link_bmi(maps, research_rows):
    """One row per map; every visit has exactly one BMI."""
    by_visit = {}
    for row in research_rows:
        visit = row[KEY]
        if not isinstance(visit, str) or not visit.strip() or visit != visit.strip():
            raise ValueError("Missing visit code in research table")
        if visit in by_visit:
            raise ValueError("Missing or duplicate visit code in research table")
        bmi = float(row["bmi_kg_m2"])
        if not math.isfinite(bmi) or bmi <= 0:
            raise ValueError("Invalid BMI")
        by_visit[visit] = bmi

    linked = []
    seen = set()
    for row in maps:
        if row["map_id"] in seen:
            raise ValueError("Duplicate map in cohort")
        if row[KEY] not in by_visit:
            raise ValueError("No research row for selected map")
        seen.add(row["map_id"])
        linked.append({**row, "bmi_kg_m2": by_visit[row[KEY]]})
    return linked


def import_fixtures(engine):
    from sqlalchemy.orm import Session

    from pulse_ep.core.ingest_queue import commit_job, enqueue, prepare_job
    from pulse_ep.core.models import EPMapAttributes, EPMapModel

    for entry in read_csv(HERE / "fixture_enrolment.csv"):
        with Session(engine) as db:
            job = enqueue(db, str(FIXTURES / entry["fixture"]))
            prepare_job(db, job)
            if job.error or job.vendor != entry["vendor"]:
                raise RuntimeError("Fixture import preparation failed")
            commit_job(db, job)
            if job.error or job.study_id is None:
                raise RuntimeError("Fixture import failed")
            attributes = (
                db.query(EPMapAttributes)
                .join(EPMapModel, EPMapModel.id == EPMapAttributes.map_id)
                .filter(EPMapModel.study_id == job.study_id)
                .all()
            )
            if not attributes:
                raise RuntimeError("No maps found in imported study")
            for item in attributes:
                item.set_attributes({KEY: entry[KEY], "analysis_cohort": COHORT})
            db.commit()


def cohort_areas(engine):
    import numpy as np
    from sqlalchemy import text
    from sqlalchemy.orm import Session

    from pulse_ep.core.models import EPMapAttributes, EPMapModel, StudyModel

    with Session(engine) as db:
        version = db.execute(text("SHOW server_version")).scalar_one()
        records = (
            db.query(EPMapModel, EPMapAttributes, StudyModel.vendor)
            .join(EPMapAttributes, EPMapAttributes.map_id == EPMapModel.id)
            .join(StudyModel, StudyModel.id == EPMapModel.study_id)
            .filter(EPMapAttributes.attributes["analysis_cohort"].astext == COHORT)
            .order_by(EPMapModel.id)
            .all()
        )
        maps = []
        for stored, attributes, vendor in records:
            current = stored.to_epmap(include_points=True)
            if current.scalar_fields[FIELD].unit != "mV":
                raise ValueError("Expected bipolar voltage in mV")
            (area,) = current.calculate_areas_for_intervals(
                [(0.0, 0.5)], FIELD, distance=None, method="openep"
            )
            # The same rule written out: whole faces, all three values present,
            # face mean strictly inside the interval; mm^2 to cm^2.
            faces = np.asarray(current.triangles, dtype=int)
            xyz = np.asarray(current.vertices, dtype=float)[faces]
            samples = np.asarray(current.get_scalar(FIELD), dtype=float)[faces]
            means = samples.mean(axis=1)
            inside = np.isfinite(samples).all(axis=1) & (means > 0) & (means < 0.5)
            face_areas = (
                np.linalg.norm(np.cross(xyz[:, 1] - xyz[:, 0], xyz[:, 2] - xyz[:, 0]), axis=1) / 200
            )
            independent = float(face_areas[inside].sum())
            np.testing.assert_allclose(area, independent, rtol=0, atol=1e-10)
            maps.append(
                {
                    KEY: attributes.attributes[KEY],
                    "vendor": vendor,
                    "map_id": stored.id,
                    "faces_in_interval": int(inside.sum()),
                    "low_voltage_area_cm2": float(area),
                    "independent_area_cm2": independent,
                }
            )
    return version, maps


def run(database_url):
    from sqlalchemy import create_engine

    with tempfile.TemporaryDirectory(prefix="pulse-ep-linked-") as scratch:
        os.environ["PULSE_EP_ENV_FILE"] = os.devnull
        os.environ["PULSE_EP_WAVEFORM_STORE_DIR"] = str(Path(scratch) / "waveforms")
        import pulse_ep
        from pulse_ep.core.models import Base

        engine = create_engine(database_url)
        try:
            Base.metadata.create_all(engine, checkfirst=False)
            import_fixtures(engine)
        finally:
            engine.dispose()

        # A second engine: the cohort is found from what the database holds.
        engine = create_engine(database_url)
        try:
            version, maps = cohort_areas(engine)
        finally:
            engine.dispose()

    linked = link_bmi(maps, read_csv(HERE / "research_bmi.csv"))
    return {
        "inputs": "Two synthetic vendor encodings of one generated bipolar field; invented visit data.",
        "pulse_ep_version": pulse_ep.__version__,
        "database": "PostgreSQL " + version,
        "analysis": {
            "field": FIELD,
            "unit": "mV",
            "interval": [0, 0.5],
            "method": "openep",
            "distance_threshold_mm": None,
        },
        "cohort": COHORT,
        "join_key": KEY,
        "observation_unit": "one map",
        "rows": linked,
        "area_absolute_tolerance_cm2": 1e-10,
        "input_sha256": {
            name: hashlib.sha256((HERE / name).read_bytes()).hexdigest()
            for name in ("research_bmi.csv", "fixture_enrolment.csv")
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--database-url", required=True, help="empty PostgreSQL database")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.database_url)
    args.out.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
