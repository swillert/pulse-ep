"""A message with a character the output encoding lacks must not end the program."""

import os
import subprocess
import sys

import pytest


@pytest.mark.parametrize("encoding", ["cp1252", "ascii"])
def test_unencodable_output_does_not_raise(encoding):
    env = dict(os.environ, PYTHONIOENCODING=encoding)
    env.pop("PYTHONUTF8", None)
    code = "import pulse_ep; print('done \\u2192 \\u0394 \\u2713')"
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, env=env)
    assert proc.returncode == 0, proc.stderr.decode(errors="replace")[-800:]
    assert b"done" in proc.stdout and b"\\u2192" in proc.stdout


def test_utf8_output_is_left_alone():
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    code = "import pulse_ep; print('\\u2192')"
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, env=env)
    assert proc.returncode == 0
    assert proc.stdout.strip() == "→".encode()
