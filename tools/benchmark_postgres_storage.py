#!/usr/bin/env python3
"""Run single-map growth and an expanding multi-study catalogue on embedded PostgreSQL.

The database is PGlite (PostgreSQL compiled to WebAssembly, one connection), not a
PostgreSQL server. Rows are produced by the application's converters but loaded with
``json_populate_recordset``, not through ``persist_study``; the timed queries are SQL
statements written in the companion ``.mjs`` file, not the application's listing
routes. ``growth_bytes`` is one value per database, repeated on every timing block.
For a PostgreSQL server and the application's own write and read paths use
``tools/benchmark_native.py``.
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from benchmark_scaling import TIERS, VENDORS, decode, write_inputs
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

from pulse_ep.core.models import (
    Base,
    EPMapAttributes,
    EPMapModel,
    StudyModel,
    measurement_points_to_models,
)


def database_fixture(study):
    """Use the public application's model conversion and actual PostgreSQL DDL."""
    (domain,) = study.epmaps
    map_row = EPMapModel.from_epmap(domain, study_id=1)
    if map_row.mesh_file:
        map_row.mesh_file = Path(map_row.mesh_file).name
    entities = {
        "studies": [StudyModel.from_study(study)],
        "epmaps": [map_row],
        "epmap_attributes": [EPMapAttributes(map_id=1, attributes=domain.attributes or {})],
        "measurement_points": measurement_points_to_models(domain.measurement_points, map_id=1),
    }
    rows = {}
    for table, models in entities.items():
        if not models or models[0].__tablename__ != table:
            raise ValueError(f"Empty or incorrect model for {table}")
        rows[table] = [
            {
                c.name: getattr(model, c.name)
                for c in model.__table__.columns
                if getattr(model, c.name) is not None
            }
            for model in models
        ]
    # SQL FLOAT arrays can carry IEEE NaN; PostgreSQL JSON cannot. The
    # row converter accepts the SQL spelling as a quoted JSON array member.
    for col in map_row.__table__.columns:
        if isinstance(col.type, postgresql.ARRAY) and col.name in rows["epmaps"][0]:
            a = np.asarray(rows["epmaps"][0][col.name])
            if np.issubdtype(a.dtype, np.floating) and not np.isfinite(a).all():
                serial = a.astype(object)
                serial[np.isnan(a)] = "NaN"
                serial[np.isposinf(a)] = "Infinity"
                serial[np.isneginf(a)] = "-Infinity"
                rows["epmaps"][0][col.name] = serial.tolist()
    dialect = postgresql.dialect()
    ddl = []
    for table in Base.metadata.sorted_tables:
        ddl.append(str(CreateTable(table).compile(dialect=dialect)))
        ddl.extend(
            str(CreateIndex(index).compile(dialect=dialect))
            for index in sorted(table.indexes, key=lambda i: i.name)
        )
    return {"ddl": ddl, "tables": rows}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--module", type=Path, help="Optional path to PGlite's dist/index.js")
    p.add_argument("--smoke", action="store_true")
    p.add_argument("--repeats", type=int, default=5)
    args = p.parse_args()
    if args.repeats < 1:
        p.error("Supply a positive repeat count")
    args.out.mkdir(parents=True, exist_ok=True)
    tiers = TIERS[:1] if args.smoke else TIERS
    results = {"database_maps": [], "database_catalogue": []}
    with tempfile.TemporaryDirectory(prefix="pulse-pg-bench-") as tmp:
        folder = Path(tmp)
        write_inputs(folder, tiers)
        for resolution, _ in tiers:
            for vendor in VENDORS:
                path = folder / str(resolution) / vendor / "synthetic_study"
                study = decode(path, vendor)
                record = database_fixture(study)
                doc = folder / "input.json"
                doc.write_text(json.dumps(record, allow_nan=False))
                mode = "catalogue" if resolution == tiers[0][0] and vendor == "ensite" else "map"
                cmd = [
                    "node",
                    str(Path(__file__).with_suffix(".mjs")),
                    str(doc),
                    str(folder),
                    vendor,
                    mode,
                    str(args.repeats),
                    "short" if args.smoke else "full",
                ]
                if args.module is not None:
                    cmd.append(str(args.module.resolve()))
                run = subprocess.run(cmd, capture_output=True, text=True)
                if run.returncode:
                    raise RuntimeError(f"{vendor}, resolution {resolution}: {run.stderr[-2500:]}")
                output = json.loads(run.stdout)
                for key in results:
                    results[key].extend(output[key])
                print(f"Completed PostgreSQL, {vendor}, resolution {resolution}", flush=True)
    for name, rows in results.items():
        with (args.out / f"{name}.csv").open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    (args.out / "database_environment.json").write_text(
        json.dumps(output["environment"], indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
