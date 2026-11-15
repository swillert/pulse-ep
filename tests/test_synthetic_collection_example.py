"""The end-to-end example of the synthetic study collection, on PostgreSQL.

``docs/guides/synthetic-study-collection.md`` takes an empty database to two
stored maps, their interval areas and two OpenEP files. This runs the same
commands — ``pulse-ep-init`` and ``examples/python/verify_synthetic_collection.py``
— as separate processes against a real PostgreSQL server and compares the
output with the table printed in the guide.

It needs a server, so it is skipped unless ``PULSE_EP_TEST_DATABASE_URL`` is
set, for example::

    PULSE_EP_TEST_DATABASE_URL=postgresql://user:password@localhost:5432/postgres pytest \\
        tests/test_synthetic_collection_example.py

The URL names any database the account may connect to and create databases
from. The test creates a database of its own beside it and drops it again.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
GUIDE = REPO / "docs" / "guides" / "synthetic-study-collection.md"
SCRIPT = REPO / "examples" / "python" / "verify_synthetic_collection.py"
SERVER_URL = os.environ.get("PULSE_EP_TEST_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    not SERVER_URL, reason="set PULSE_EP_TEST_DATABASE_URL to run against PostgreSQL"
)


def guide_table() -> dict[str, dict]:
    """The expected results as the guide prints them, keyed by vendor."""
    rows = {}
    for line in GUIDE.read_text(encoding="utf-8").splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) == 7 and cells[0] in ("CARTO 3", "EnSite X"):
            vendor = "carto" if cells[0].startswith("CARTO") else "ensite"
            numbers = [float(cell.replace(",", "")) for cell in cells[1:]]
            rows[vendor] = dict(
                zip(
                    (
                        "vertices",
                        "faces",
                        "points",
                        "eligible_faces",
                        "interval_area_cm2",
                        "total_area_cm2",
                    ),
                    numbers,
                    strict=True,
                )
            )
    assert set(rows) == {"carto", "ensite"}, "the guide's result table was not found"
    return rows


@pytest.fixture
def database():
    """An empty database of this test's own on the given server; dropped afterwards."""
    sa = pytest.importorskip("sqlalchemy")
    from sqlalchemy.engine import make_url

    name = f"pulse_ep_e2e_{secrets.token_hex(6)}"
    admin = sa.create_engine(SERVER_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(sa.text(f'CREATE DATABASE "{name}"'))
    url = make_url(SERVER_URL).set(database=name).render_as_string(hide_password=False)
    try:
        yield url
    finally:
        with admin.connect() as connection:
            connection.execute(sa.text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


def _run(command, env, cwd):
    result = subprocess.run(command, env=env, cwd=cwd, capture_output=True, text=True, timeout=600)
    assert result.returncode == 0, f"{command}\n{result.stdout}\n{result.stderr}"
    return result


def _counts(url) -> dict[str, int]:
    import sqlalchemy as sa

    engine = sa.create_engine(url)
    try:
        with engine.connect() as connection:
            return {
                table: connection.execute(sa.text(f"select count(*) from {table}")).scalar_one()
                for table in ("studies", "epmaps", "measurement_points", "users", "colormaps")
            }
    finally:
        engine.dispose()


def test_guide_runs_from_an_empty_database_to_the_documented_results(database, tmp_path):
    # The documented URL form, with the bare scheme the guide and .env.example use.
    assert database.startswith("postgresql://")
    env_file = tmp_path / "example.env"
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("PULSE_EP_") and key != "SERVER_SOFTWARE"
    }
    env.update(PULSE_EP_DATABASE_URL=database, PULSE_EP_ENV_FILE=str(env_file))

    init = _run(
        [
            sys.executable,
            "-m",
            "pulse_ep.cli.init",
            "--non-interactive",
            "--database-url",
            database,
            "--env-file",
            str(env_file),
            "--waveform-dir",
            str(tmp_path / "waves"),
            "--drop-dir",
            str(tmp_path / "drop"),
            "--admin-user",
            "synthetic-admin",
        ],
        env,
        tmp_path,
    )
    assert "connected" in init.stdout
    assert "created 'synthetic-admin' (admin)" in init.stdout
    assert re.search(r"PULSE_EP_JWT_SECRET_KEY='[^']{40,}'", env_file.read_text())
    assert "PULSE_EP_ALLOW_SELF_REGISTRATION='0'" in env_file.read_text()

    out = tmp_path / "synthetic-results"
    first = _run([sys.executable, str(SCRIPT), "--out", str(out)], env, tmp_path)
    results = {row["vendor"]: row for row in json.loads((out / "results.json").read_text())}
    # The importers print their progress first; the script ends with the table as JSON.
    printed = first.stdout[first.stdout.rindex("[\n  {") :]
    assert json.loads(printed) == list(results.values())

    for vendor, expected in guide_table().items():
        row = results[vendor]
        for key in ("vertices", "faces", "points", "eligible_faces"):
            assert row[key] == expected[key], (vendor, key)
        # The guide prints ten decimals.
        assert row["interval_area_cm2"] == pytest.approx(expected["interval_area_cm2"], abs=5e-11)
        assert row["total_area_cm2"] == pytest.approx(expected["total_area_cm2"], abs=5e-11)
        assert (out / row["mat_file"]).stat().st_size > 0

    stored = _counts(database)
    assert (stored["studies"], stored["epmaps"], stored["measurement_points"]) == (2, 2, 128)
    assert stored["users"] == 1 and stored["colormaps"] > 0

    # A second run finds both studies and writes nothing.
    _run([sys.executable, str(SCRIPT), "--out", str(out)], env, tmp_path)
    assert _counts(database) == stored
