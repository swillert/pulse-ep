"""The files that state the version, and what they may say before a release exists.

``docs/release-process.md`` asks for ``pyproject.toml``, the package, the
citation file and the changelog to be updated together. A version DOI exists
only after Zenodo has archived the release, so the citation file must not
carry the DOI of an earlier one, and nothing in the tree may still call
itself a revision candidate.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

import pulse_ep

REPO = Path(__file__).resolve().parents[1]
VERSION = pulse_ep.__version__

#: Version DOIs of earlier releases (docs/release-process.md, changelog).
EARLIER_VERSION_DOIS = {
    "10.5281/zenodo.24846287",  # 0.7.0
    "10.5281/zenodo.24866309",  # 0.7.1
    "10.5281/zenodo.24873099",  # 0.7.2
    "10.5281/zenodo.24876389",  # 0.7.3
    "10.5281/zenodo.22675729",  # 0.6.0
    "10.5281/zenodo.22435908",  # 0.2.0
    "10.5281/zenodo.20263543",  # 0.1.0-softwarex
}
CONCEPT_DOI = "10.5281/zenodo.20263542"


def _text(name: str) -> str:
    return (REPO / name).read_text(encoding="utf-8")


def _citation() -> dict:
    yaml = pytest.importorskip("yaml")
    return yaml.safe_load(_text("CITATION.cff"))


def test_the_version_is_a_public_release_number():
    assert re.fullmatch(r"\d+\.\d+\.\d+", VERSION), VERSION  # no local part such as +softx.r1.1


def test_project_metadata_and_package_agree():
    declared = re.search(r'^version = "([^"]+)"', _text("pyproject.toml"), flags=re.M).group(1)
    assert declared == VERSION


def test_citation_file_agrees_and_carries_no_earlier_doi():
    citation = _citation()
    assert str(citation["version"]) == VERSION
    assert str(citation.get("doi", "")) not in EARLIER_VERSION_DOIS
    if "date-released" not in citation:
        # Not released yet: there cannot be a DOI of this version either.
        assert "doi" not in citation
    concept = [entry["value"] for entry in citation["identifiers"] if entry["type"] == "doi"]
    assert concept == [CONCEPT_DOI]


def test_changelog_opens_with_this_version():
    headings = re.findall(r"^## \[([^\]]+)\]( — (.+))?$", _text("docs/changelog.md"), flags=re.M)
    names = [name for name, _, _ in headings]
    assert names[0] == "Unreleased"
    assert names[1] == VERSION
    state = headings[1][2]
    assert state == "unreleased" or re.fullmatch(r"\d{4}-\d{2}-\d{2}", state)
    # Released in the changelog means released in the citation file, and the reverse.
    assert (state == "unreleased") == ("date-released" not in _citation())


def test_nothing_still_calls_itself_a_revision_candidate():
    stale = re.compile(r"softx\.r\d|revision candidate|\+softx", flags=re.I)
    hits = []
    for pattern in ("*.md", "*.cff", "*.toml", "*.yml", "*.yaml", "*.py", "*.m", "*.R", "*.sh"):
        for path in REPO.rglob(pattern):
            relative = path.relative_to(REPO).as_posix()
            if relative.startswith((".", "site/", "build/", "dist/")) or "/." in relative:
                continue
            if path == Path(__file__).resolve() or ".egg-info" in relative:
                continue
            if stale.search(path.read_text(encoding="utf-8", errors="ignore")):
                hits.append(relative)
    assert hits == []


def test_readme_installs_from_the_release_tag_and_not_from_an_index():
    readme = _text("README.md")
    assert f"git clone --branch v{VERSION} https://github.com/swillert/pulse-ep.git" in readme
    assert "no package on PyPI" in readme
    # No command line that would fetch the distribution by name from an index.
    for line in readme.splitlines():
        if "pip install" in line and "does not install" not in line:
            assert not re.search(r"pip install (?:-U |--upgrade )?[\"']?pulse-ep(?![\w-])", line), (
                line
            )
    assert "under review at SoftwareX" in readme
    assert f"Version {VERSION}. Zenodo. <https://doi.org/{CONCEPT_DOI}>" in readme


def test_architecture_names_the_area_module():
    assert "`surface_area`" in _text("ARCHITECTURE.md")
