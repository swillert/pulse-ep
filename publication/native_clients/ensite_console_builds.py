"""Console build of EnSite X DIF files, read from CSV preambles in the same directory.

A DIF surface file does not name the console software that wrote it. DxL tables
exported beside it do, in a line ``Exported from Software Version: <build>``.
This script attributes to each distinct DIF file (by SHA-256 of its bytes) the
builds named by CSV files in its directory and writes counts only.

    python ensite_console_builds.py DIRECTORY [ARCHIVE ...] --output builds.json

Directories are walked. ZIP archives are read in place; a 7-Zip archive is
unpacked into a temporary directory (needs ``py7zr``).
"""

import argparse
import hashlib
import json
import os
import re
import tempfile
import zipfile
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree

DIF = re.compile(r"(?:contact_mapping_model.*|model_groups|dif\d+)\.xml", re.IGNORECASE)
BUILD = re.compile(rb"^Exported from Software Version:[ \t]*([0-9.]+)[ \t]*$", re.MULTILINE)


def inspect(names, read):
    grouped = defaultdict(list)
    for name in names:
        p = PurePosixPath(name)
        if not p.name.startswith("._"):
            grouped[p.parent].append(name)
    for files in grouped.values():
        difs = [name for name in files if DIF.fullmatch(PurePosixPath(name).name)]
        if not difs:
            continue
        builds = set()
        for name in files:
            if name.lower().endswith(".csv"):
                header = read(name, 4096).replace(b"\r", b"")
                builds.update(x.decode("ascii") for x in BUILD.findall(header))
        for name in difs:
            body = read(name, -1)
            version = ElementTree.fromstring(body).findtext(".//DIFHeader/Version", "unknown")
            yield hashlib.sha256(body).digest(), builds, version


def aggregate(paths):
    known = defaultdict(set)
    formats = {}
    for path in paths:
        if path.is_file() and not zipfile.is_zipfile(path):
            import py7zr

            with tempfile.TemporaryDirectory() as folder:
                with py7zr.SevenZipFile(path, "r") as archive:
                    archive.extractall(folder)
                aggregate_into(known, formats, Path(folder))
            continue
        aggregate_into(known, formats, path)
    versions = Counter(", ".join(sorted(v)) or "unknown" for v in known.values())
    return {
        "distinct_xml_files_by_format": dict(Counter(formats.values())),
        "distinct_xml_files_by_same_folder_console_build": dict(versions),
    }


def aggregate_into(known, formats, path):
    if path.is_dir():

        def read(name, size):
            with (path / name).open("rb") as stream:
                return stream.read(size)

        names = [str((Path(d) / f).relative_to(path)) for d, _, fs in os.walk(path) for f in fs]
        found = list(inspect(names, read))
    else:
        with zipfile.ZipFile(path) as archive:

            def read(name, size):
                with archive.open(name) as stream:
                    return stream.read(size)

            found = list(inspect(archive.namelist(), read))
    for digest, builds, version in found:
        known[digest].update(builds)
        formats[digest] = version


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    options.output.write_text(json.dumps(aggregate(options.inputs), indent=2) + "\n")
