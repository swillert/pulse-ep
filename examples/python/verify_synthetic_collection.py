"""Import the two synthetic exports into the configured database and verify them.

The worked example of ``docs/guides/synthetic-study-collection.md``: queue,
prepare and commit each export, reopen the stored maps, compare the interval
area with a value computed here from the stored arrays and with the reference,
and write each map as an OpenEP ``.mat`` file. Results go to
``synthetic-results/`` in the working directory unless ``--out`` says otherwise.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.io import loadmat

from pulse_ep.core.database import get_db_session
from pulse_ep.core.ingest_queue import commit_job, enqueue, prepare_job
from pulse_ep.core.models import EPMapModel, StudyModel
from pulse_ep.core.openep import write_userdata_payload
from pulse_ep.core.openep_io import stored_userdata

parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
parser.add_argument("--out", default="synthetic-results", help="Directory for the results.")
args = parser.parse_args()

# The fixtures of this source tree, wherever the script is started from.
FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "synthetic"
OUT = Path(args.out)
OUT.mkdir(parents=True, exist_ok=True)
EXPECTED = {"carto": 2.568303142439367, "ensite": 2.5681827809677746}
results = []

for vendor, expected_area in EXPECTED.items():
    source = FIXTURES / vendor / "synthetic_study"
    if not source.is_dir():
        raise FileNotFoundError(source)
    with get_db_session() as db:
        job = enqueue(db, str(source))
        if job.vendor != vendor:
            raise RuntimeError(f"{vendor} fixture detected as {job.vendor}: {job.error}")
        prepare_job(db, job)
        if job.error or len(job.plan["studies"]) != 1:
            raise RuntimeError(f"{vendor} import plan: {job.error or job.plan}")
        commit_job(db, job)
        if job.error or job.study_id is None:
            raise RuntimeError(f"{vendor} commit failed: {job.error}")
        study_id = job.study_id

    # Query the persisted record from a fresh session; no dependence on row order.
    with get_db_session() as db:
        study = db.query(StudyModel).filter_by(id=study_id, vendor=vendor).one()
        model = db.query(EPMapModel).filter_by(study_id=study.id).one()
        epmap = model.to_epmap(include_points=True)
        name = "voltage_bipolar"
        values = np.asarray(epmap.get_scalar(name), dtype=float)
        assert epmap.scalar_fields[name].unit == "mV"
        vertices = np.asarray(epmap.vertices)
        faces = np.asarray(epmap.triangles, dtype=int)
        assert (len(vertices), len(faces), len(epmap.measurement_points)) == (962, 1920, 64)
        assert np.isfinite(values).all()

        # Two bins place an exact 0.5 mV mean in the second bin.
        intervals = [(0.0, 0.5), (0.5, 1.0)]
        first_area = float(epmap.calculate_areas_for_intervals(intervals, name, distance=None)[0])
        a, b, c = vertices[faces].transpose(1, 0, 2)
        face_area = np.linalg.norm(np.cross(b - a, c - a), axis=1) / 200.0
        mean = values[faces].mean(axis=1)
        low = (mean >= 0.0) & (mean < 0.5)
        assert int(low.sum()) == 30
        np.testing.assert_allclose(first_area, face_area[low].sum(), rtol=1e-6, atol=1e-7)
        np.testing.assert_allclose(first_area, expected_area, rtol=1e-6, atol=1e-7)

        target = OUT / f"{vendor}.mat"
        write_userdata_payload(stored_userdata(db, model), target)
        exported = loadmat(target, simplify_cells=True)["userdata"]
        triangulation = exported["surface"]["triRep"]
        np.testing.assert_allclose(triangulation["X"], vertices)
        np.testing.assert_array_equal(triangulation["Triangulation"], faces + 1)
        results.append(
            {
                "vendor": vendor,
                "vertices": len(vertices),
                "faces": len(faces),
                "points": len(epmap.measurement_points),
                "eligible_faces": int(low.sum()),
                "interval_area_cm2": first_area,
                "total_area_cm2": float(face_area.sum()),
                "mat_file": target.name,
            }
        )

(OUT / "results.json").write_text(json.dumps(results, indent=2) + "\n")
print(json.dumps(results, indent=2))
