"""Regression tests for synthetic export size labels and the unmasked area query."""

import os
from pathlib import Path

import numpy as np
import pytest
from lxml import etree

TOOLS = Path(__file__).resolve().parents[1] / "tools"
FIXTURES = TOOLS.parent / "tests/fixtures/synthetic"


@pytest.fixture
def benchmark(monkeypatch):
    monkeypatch.syspath_prepend(str(TOOLS))
    import benchmark_scaling

    return benchmark_scaling


def test_fixture_declares_actual_faces_and_acquisition_rows():
    directory = FIXTURES / "ensite" / "synthetic_study"
    volume = etree.parse(next(directory.glob("*Contact_Mapping_Model*.xml"))).find(".//Volume")
    triangles = volume.find("Polygons")
    declared = int(triangles.get("number"))
    assert len(triangles.text.split()) == 3 * declared
    origins = volume.find("Surface_of_origin")
    assert len(origins.text.split()) == int(origins.get("number")) == declared
    lines = (directory / "Contact_Mapping/Map_PP_bi.csv").read_text().splitlines()
    header = int(next(s.split(",")[1] for s in lines if s.startswith("Data starts in row,")))
    points = int(next(s.split(",")[1] for s in lines if s.startswith("# mapping pts:,")))
    assert points == len(lines[header:])


@pytest.mark.parametrize("vendor", ["carto", "ensite"])
def test_unmasked_vendor_field_with_acquisition_points(benchmark, vendor):
    directory = FIXTURES / vendor / "synthetic_study"
    study = benchmark.decode(directory, vendor)
    (epmap,) = study.epmaps
    assert len(epmap.measurement_points) > 0
    bins = [(0.0, 0.5), (0.5, 3.0)]
    actual = epmap.calculate_areas_for_intervals(bins, scalar_name="voltage_bipolar")
    expected = benchmark.independent_areas(epmap, bins)
    np.testing.assert_allclose(actual, expected, rtol=1e-7, atol=1e-9)


@pytest.mark.skipif(os.name != "posix", reason="process high-water measurement uses getrusage")
def test_scaled_input_and_projected_waveform_roundtrip(tmp_path, benchmark):
    benchmark.write_inputs(tmp_path, [(12, 8)])
    for vendor in benchmark.VENDORS:
        result = benchmark.measure_map(tmp_path / "12" / vendor / "synthetic_study", vendor, 12, 8)
        assert (result["vertices"], result["triangles"], result["points"]) == (122, 240, 8)
        assert result["source_bytes"] > 0
    signal = benchmark.measure_signals(tmp_path / "waveforms", 32)
    assert signal["signal_bytes"] == 32 * 16 * 4
    assert signal["parquet_bytes"] > 0
