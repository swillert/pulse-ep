"""The source archive must hold what the tests and the guides refer to.

The manifest of 0.6.0 listed neither ``tools/`` nor ``*.R``, ``*.mjs`` and
``*.json`` files. During the work on 0.7.0 tests and guides came to depend on
such files, and the suite run from an archive built with the old manifest
ended with three errors and two failures. ``MANIFEST.in`` is evaluated here
the way setuptools evaluates it.
"""

from __future__ import annotations

import fnmatch
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]

#: Tracked files that are deliberately not shipped.
NOT_SHIPPED = {".gitignore", ".gitattributes", ".gitlab-ci.yml", ".github/workflows/tests.yml"}

#: Added by setuptools without a MANIFEST.in line.
ADDED_BY_SETUPTOOLS = {"pyproject.toml", "README.md", "LICENSE", "MANIFEST.in"}


def _matched_by_manifest() -> set[str]:
    """The files ``MANIFEST.in`` selects, by the four directives it uses.

    Evaluated here rather than through setuptools, which a fresh virtual
    environment does not contain: ``include`` matches paths from the root (a
    ``*`` does not cross a directory), ``recursive-include`` matches file
    names below a directory, ``graft`` takes a directory whole and
    ``global-exclude`` removes by file name. Any other directive fails the
    test, so this stays in step with the file.
    """
    files = [
        path.relative_to(REPO).as_posix()
        for path in REPO.rglob("*")
        if path.is_file() and ".git/" not in path.relative_to(REPO).as_posix() + "/"
    ]
    selected: set[str] = set()
    for line in (REPO / "MANIFEST.in").read_text(encoding="utf-8").splitlines():
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        directive, arguments = words[0], words[1:]
        if directive == "include":
            for pattern in arguments:
                selected |= {
                    name
                    for name in files
                    if name.count("/") == pattern.count("/") and fnmatch.fnmatchcase(name, pattern)
                }
        elif directive == "recursive-include":
            directory, patterns = arguments[0], arguments[1:]
            selected |= {
                name
                for name in files
                if name.startswith(directory + "/")
                and any(fnmatch.fnmatchcase(name.rsplit("/", 1)[1], p) for p in patterns)
            }
        elif directive == "graft":
            selected |= {name for name in files if name.startswith(arguments[0] + "/")}
        elif directive == "global-exclude":
            selected = {
                name
                for name in selected
                if not any(
                    fnmatch.fnmatchcase(part, pattern)
                    for pattern in arguments
                    for part in name.split("/")
                )
            }
        else:
            raise AssertionError(f"MANIFEST.in directive not handled by this test: {directive}")
    return selected


def _tracked() -> list[str]:
    if not (REPO / ".git").exists():
        pytest.skip("not a git checkout: an unpacked source archive has no list to compare with")
    listed = subprocess.run(
        ["git", "ls-files"], cwd=REPO, capture_output=True, text=True, check=True
    )
    return [name for name in listed.stdout.splitlines() if (REPO / name).is_file()]


def test_every_tracked_file_outside_the_package_is_in_the_archive():
    tracked = _tracked()
    matched = _matched_by_manifest()
    missing = [
        name
        for name in tracked
        if not name.startswith("src/")  # the package and its data come from pyproject.toml
        and name not in matched
        and name not in ADDED_BY_SETUPTOOLS
        and name not in NOT_SHIPPED
    ]
    assert missing == []


@pytest.mark.parametrize(
    "name",
    [
        "tools/benchmark_scaling.py",  # imported by tests/test_scaling_benchmark.py
        "tools/audit_native_surfaces.py",  # run by tests/test_native_audit_public_fixtures.py
        "tools/make_synthetic_fixtures.py",
        "tools/upgrade_legacy_database.sql",  # named by the changelog and the migration guide
        "tests/browser/area_methods.mjs",
        "tests/r/test_area_methods.R",
        "publication/mcp_evaluation/model_tasks.json",
        "examples/python/verify_synthetic_collection.py",
        "docs/guides/synthetic-study-collection.md",
        ".env.example",
    ],
)
def test_files_the_tests_and_guides_need_are_listed(name):
    assert (REPO / name).is_file()
    assert name in _matched_by_manifest()


def test_package_data_patterns_cover_templates_static_files_and_migrations():
    """The wheel is built from these patterns; a server without templates does not start."""
    tomllib = pytest.importorskip("tomllib")  # standard library from Python 3.11

    config = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    data = config["tool"]["setuptools"]["package-data"]
    assert data["pulse_ep.server"] == ["static/**/*", "templates/**/*"]
    assert "versions/*.py" in data["pulse_ep.migrations"]
    package = REPO / "src" / "pulse_ep"
    assert list((package / "server" / "templates").glob("*.html"))
    assert list((package / "migrations" / "versions").glob("*.py"))
