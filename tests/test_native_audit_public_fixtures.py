"""The native-surface audit must pass on the two public fixtures a reader can try it on."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "synthetic"


@pytest.mark.parametrize("vendor", ["carto", "ensite"])
def test_audit_passes_on_public_fixture(vendor, tmp_path):
    output = tmp_path / "audit.json"
    run = subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools" / "audit_native_surfaces.py"),
            "--output",
            str(output),
            vendor,
            str(FIXTURES / vendor / "synthetic_study"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 0, run.stderr
    result = json.loads(output.read_text())
    assert result["exceptions"] == {}
    assert result["counts"]["files_failing"] == 0
    assert result["counts"]["files_passing"] >= 1
