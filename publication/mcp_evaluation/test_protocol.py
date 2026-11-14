"""Dispatch actual MCP stdio requests and compare with direct REST and independent reductions."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


def test_quantitative_tools_on_both_synthetic_exports(tmp_path):
    pytest.importorskip("mcp")
    pytest.importorskip("flask_jwt_extended")
    here = Path(__file__).resolve().parent
    result = tmp_path / "results.json"
    env = {**os.environ, "PYTHONPATH": str(here.parents[1] / "src")}
    subprocess.run(
        [sys.executable, str(here / "evaluate.py"), "--repeats", "1", "--output", str(result)],
        env=env,
        check=True,
        capture_output=True,
        text=True,
        timeout=90,
    )
    checks = json.loads(result.read_text())["checks"]
    assert len(checks) == 18
    assert all(row["passed"] for row in checks)
