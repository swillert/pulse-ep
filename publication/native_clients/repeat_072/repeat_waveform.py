"""Section 3.4 with release 0.7.2: point -> waveform row -> authenticated Parquet.

Reads runtime.json of the private demonstration service, runs the shipped example
(examples/python/plot_point_waveforms.py) and writes an aggregate record: counts,
sampling rate, gain, annotation offset and whether the download equals the stored
file. No signal values and no clinical names are written.
"""

# ruff: noqa

import hashlib
import importlib.util
import json
import os
import pathlib
import sys

import pulse_ep

W = pathlib.Path(sys.argv[1])
repo = pathlib.Path(sys.argv[2])
out = pathlib.Path(sys.argv[3])
cfg = json.loads((W / "runtime.json").read_text())
os.environ.update(
    PULSE_EP_BASE_URL=cfg["base_url"],
    PULSE_EP_USERNAME=cfg["username"],
    PULSE_EP_PASSWORD=cfg["password"],
)
spec = importlib.util.spec_from_file_location(
    "ppw", repo / "examples/python/plot_point_waveforms.py"
)
ppw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ppw)
payload, point, table, metadata, context, raw = ppw.retrieve(
    cfg["map_id"], str(cfg["point_source_id"])
)
ppw.make_figure(payload, point, table, metadata, context, out / "point_waveforms.png")
digest = hashlib.sha256(raw).hexdigest()
stored = [p for p in (W / "waveforms").rglob("*.parquet")]
matches = [p for p in stored if hashlib.sha256(p.read_bytes()).hexdigest() == digest]
ann = context["annotations"]
fs = float(metadata["sample_rate"])
record = {
    "pulse_ep_version": pulse_ep.__version__,
    "map_vertices": len(payload["mesh_data"]["vertices"]),
    "map_triangles": len(payload["mesh_data"]["faces"]),
    "recording_samples": table.num_rows,
    "recording_channels": len(metadata["channels"]),
    "parquet_columns": table.num_columns,  # the channels and one time column
    "export_version": metadata["meta"].get("export_version"),
    "sample_rate_hz": fs,
    "displayed_samples": int(
        (
            abs((__import__("numpy").arange(table.num_rows) * 1000 / fs) - ann["reference"]) <= 250
        ).sum()
    ),
    "display_half_window_ms": 250,
    "channels": {r: context["mapping_channels"][r] for r in ("unipolar", "bipolar", "reference")},
    "gain_mv_per_count": metadata["meta"].get("gain_mv"),
    "map_annotation_relative_ms": (ann["map"] - ann["reference"]) * 1000 / fs
    if ann.get("map") is not None
    else None,
    "annotation_samples": {"reference": ann["reference"], "map": ann.get("map")},
    "waveform_rows_for_point": sum(
        1
        for w in payload["waveforms"]
        if str(w.get("point_source_id")) == str(cfg["point_source_id"])
    ),
    "stored_parquet_files": len(stored),
    "download_sha256": digest,
    "download_matches_store": len(matches) == 1,
}
(out / "carto-waveform-example-072.json").write_text(json.dumps(record, indent=2))
print(json.dumps(record, indent=2))
