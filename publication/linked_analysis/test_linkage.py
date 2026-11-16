"""The join of map results to the visit table, and the example on a PostgreSQL server."""

import importlib.util
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SERVER_URL = os.environ.get("PULSE_EP_TEST_DATABASE_URL")

_spec = importlib.util.spec_from_file_location("link_visit_table", HERE / "link_visit_table.py")
link = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(link)
KEY = link.KEY

MAPS = [
    {"map_id": 1, KEY: "visit-a"},
    {"map_id": 2, KEY: "visit-a"},
    {"map_id": 3, KEY: "visit-b"},
]
BMIS = [
    {KEY: "visit-b", "bmi_kg_m2": "31.2"},
    {KEY: "visit-a", "bmi_kg_m2": "24.6"},
]


def test_several_maps_share_a_visit_and_row_order_does_not_matter():
    assert [row["bmi_kg_m2"] for row in link.link_bmi(MAPS, BMIS)] == [24.6, 24.6, 31.2]


def test_map_without_a_visit_row_is_an_error():
    with pytest.raises(ValueError, match="No research row"):
        link.link_bmi(MAPS, BMIS[:1])


def test_visit_listed_twice_is_an_error():
    with pytest.raises(ValueError, match="duplicate visit"):
        link.link_bmi(MAPS, BMIS + BMIS[:1])


@pytest.mark.parametrize("code", ["", "  ", None, " visit-a"])
def test_empty_or_padded_visit_code_is_an_error(code):
    with pytest.raises(ValueError, match="Missing"):
        link.link_bmi(MAPS, [{KEY: code, "bmi_kg_m2": 25}])


def test_map_listed_twice_is_an_error():
    with pytest.raises(ValueError, match="Duplicate map"):
        link.link_bmi(MAPS + MAPS[:1], BMIS)


@pytest.mark.parametrize("value", ["NaN", "inf", "0", "-1"])
def test_invalid_bmi_is_an_error(value):
    with pytest.raises(ValueError, match="Invalid BMI"):
        link.link_bmi(MAPS, [{KEY: "visit-a", "bmi_kg_m2": value}])


@pytest.mark.skipif(not SERVER_URL, reason="set PULSE_EP_TEST_DATABASE_URL to run on PostgreSQL")
def test_example_reproduces_the_archived_result(tmp_path):
    sa = pytest.importorskip("sqlalchemy")
    from sqlalchemy.engine import make_url

    name = f"pulse_ep_linked_{secrets.token_hex(6)}"
    admin = sa.create_engine(SERVER_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(sa.text(f'CREATE DATABASE "{name}"'))
    url = make_url(SERVER_URL).set(database=name).render_as_string(hide_password=False)
    out = tmp_path / "result.json"
    try:
        subprocess.run(
            [
                sys.executable,
                str(HERE / "link_visit_table.py"),
                "--database-url",
                url,
                "--out",
                out,
            ],
            env={**os.environ, "PYTHONPATH": str(HERE.parents[1] / "src")},
            check=True,
            capture_output=True,
            text=True,
            timeout=300,
        )
    finally:
        with admin.connect() as connection:
            connection.execute(sa.text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()
    got = json.loads(out.read_text())
    archived = json.loads((HERE / "result.json").read_text())
    assert got["rows"] == archived["rows"]
    assert got["analysis"] == archived["analysis"]
    assert [(row["vendor"], row["faces_in_interval"], row["bmi_kg_m2"]) for row in got["rows"]] == [
        ("carto", 30, 24.6),
        ("ensite", 30, 31.2),
    ]
