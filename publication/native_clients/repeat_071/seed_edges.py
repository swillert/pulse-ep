# ruff: noqa -- kept as run
import json
import os
from pathlib import Path

root = Path(__file__).parent
os.environ.update(json.loads((root / "runtime.json").read_text()))
import numpy as np

from pulse_ep import EPMap
from pulse_ep.core.database import get_db_session
from pulse_ep.core.measurement import MeasurementPoint
from pulse_ep.core.models import EPMapModel, persist_study, waveform_row
from pulse_ep.core.openep import write_userdata_payload
from pulse_ep.core.openep_io import stored_userdata
from pulse_ep.core.placed_point import ABLATION, PlacedPoint
from pulse_ep.core.study import Study
from pulse_ep.core.waveform import FilesystemStore, Waveform

v = np.array([[0, 0, 0], [10, 0, 0], [0, 10, 0], [0, 0, 10]], float)
t = np.array([[0, 1, 2], [0, 3, 1], [0, 2, 3], [1, 3, 2]])
configs = []
with get_db_session() as s:
    for count, samples in [(0, 4), (1, 1), (1, 4), (2, 4), (3, 4)]:
        name = f"edge-{count}-{samples}"
        m = EPMap(name, name, vertices=v, triangles=t)
        m.register_scalar("voltage", np.array([1, np.nan, 2, 3]), kind="voltage_bipolar")
        for i in range(count):
            p = MeasurementPoint(
                v[i],
                source_id=str(i),
                tags=["Scar"] if i == 0 else ["Scar", "Comment"] if i == 2 else [],
                annotations={"reference": 1, "map": 1, "woi_from": -1, "woi_to": 1},
            )
            p.add("lat", 0, "activation_time")
            m.measurement_points.append(p)
        study = Study(
            name,
            [m],
            vendor="carto",
            placed_points=[PlacedPoint(type=ABLATION, position=p) for p in v[:count]],
        )
        sm = persist_study(s, study)
        model = s.query(EPMapModel).filter_by(study_id=sm.id).one()
        if count:
            wave = Waveform(
                data=np.arange(samples * 3, dtype=float).reshape(samples, 3),
                sample_rate=1000,
                channels=["BIP", "V1", "V2"],
                units=["mV"] * 3,
                signal_type="ecg",
                meta={
                    "map_name": name,
                    "start_time": 0,
                    "points": [{"point_id": "0", "mapping_channels": {"bipolar": "BIP"}}],
                },
            )
            store = FilesystemStore(os.environ["PULSE_EP_WAVEFORM_STORE_DIR"])
            uri = store.write(wave, name)
            s.add(waveform_row(wave, uri, study_id=sm.id, map_id=model.id, point_source_id="0"))
            s.commit()
        u = stored_userdata(s, model, include_signals=True, ablation_scope="study")
        write_userdata_payload(u, root / f"edge{model.id}.mat")
        configs.append(dict(id=model.id, points=count, samples=samples))
(root / "edges.json").write_text(json.dumps(configs))
print("seeded boundary controls", flush=True)
