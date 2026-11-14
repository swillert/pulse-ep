"""Run the native R area client against Flask on the two public vendor fixtures.

From the repository root: PYTHONPATH=src python tests/r/verify_http_areas.py
Requires the Python server dependencies and Rscript with httr2 and jsonlite.
"""

import argparse
import importlib
import json
import os
import secrets
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from flask_jwt_extended import create_access_token
from werkzeug.serving import make_server

from pulse_ep.core.importers.carto import CartoImporter
from pulse_ep.core.importers.ensite import EnsiteImporter
from pulse_ep.core.importers.source import DirSource


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, help="CSV of synthetic area comparisons in cm²")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    module = importlib.import_module("pulse_ep.server.app")
    maps = {}
    cases = []
    intervals = [[0.0, 0.5], [0.5, 2.0], [2.0, 5.0]]
    for map_id, (vendor, importer) in enumerate(
        [("carto", CartoImporter()), ("ensite", EnsiteImporter())], 1
    ):
        source = DirSource(root / "tests" / "fixtures" / "synthetic" / vendor / "synthetic_study")
        epmap = importer.commit(importer.prepare(source), source)[0].epmaps[0]
        maps[map_id] = epmap
        scalar = next(
            name for name, field in epmap.scalar_fields.items() if field.kind == "voltage_bipolar"
        )
        for method in ("triangle_mean", "openep", "piecewise_linear"):
            for radius in (None, 0.0, 5.0):
                expected = epmap.calculate_areas_for_intervals(
                    intervals, scalar, radius, method=method
                )
                cases.append(
                    dict(
                        vendor=vendor,
                        map_id=map_id,
                        scalar=scalar,
                        intervals=intervals,
                        method=method,
                        radius=radius,
                        expected=list(expected),
                    )
                )

    # The database retrieval boundary supplies the same public imports to both clients.
    module.get_epmap_from_db = lambda index: maps[index]
    module.app.config["JWT_SECRET_KEY"] = secrets.token_hex(32)
    with module.app.app_context():
        token = create_access_token(identity="synthetic-area-test")
    server = make_server("127.0.0.1", 0, module.app)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with TemporaryDirectory() as tmp:
            casefile = Path(tmp) / "cases.json"
            casefile.write_text(json.dumps(cases))
            env = {**os.environ, "PULSE_EP_R_TEST_TOKEN": token}
            subprocess.run(
                [
                    "Rscript",
                    "--vanilla",
                    str(root / "tests/r/verify_http_areas.R"),
                    str(casefile),
                    f"http://127.0.0.1:{server.server_port}",
                    *([str(args.results.resolve())] if args.results else []),
                ],
                cwd=root,
                env=env,
                check=True,
            )
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


if __name__ == "__main__":
    main()
