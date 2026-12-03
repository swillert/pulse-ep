"""EnSite DxL row-wise, point/group-linked waveform exports.

These are distinct from the continuous ``t_dws`` tables: a row contains a
whole signal, with an explicit sample rate and zero-based sample columns.
Amplitude units are not inferred from the magnitudes of the stored values.

**Rows shorter than the file declares.** ``Waveform samples exported:`` and
the header give one length for the file; a row can hold fewer cells. In a
clinical 6.0.0.683129 export (DxL file version 11, 2 001 samples at 2 kHz
declared) the 36 points of one freeze group of 191 had rows of 1 986 samples
on 68 of that group's 77 traces — 28 to 36 of 6 024 rows per file. The row
states no length of its own, only ``startTime (abs)``. That its first cell is
the sample at that time was checked against the preceding freeze group, which
overlaps it by 547 samples: each of the 168 short rows in the five bipole and
unipole files equals the same trace of that group sample for sample over the
overlap. (The omnipolar roving trace is derived per point and differs between
groups, short or not.) The final 15 samples (7.5 ms) are the ones not exported.

Such a row is imported with the samples it has. Its length is the stored
window's own (``n_samples``), its time axis starts at zero like every other,
and ``meta`` records the declared length and the number missing at the end.
Nothing is padded: a filled-in value would be indistinguishable from a
measured one in every later read.

**Strict unless a report is passed.** Tolerating such rows and accounting for
them are one decision, made by one argument: :func:`iter_dxl_waveforms` with a
:class:`DxlSignalReport` imports short rows, leaves unreadable ones out and
counts both in the report; without one it raises ``ValueError`` at the first
such row. There is no way to ask for the tolerance without receiving the
count, so a file cannot be read short or lose rows without someone holding the
numbers. Every import path passes a report
(:func:`pulse_ep.core.importers.ensite.iter_waveforms`) and logs it; the strict
form is what a direct call gets.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

import numpy as np

from pulse_ep.core.waveform import UNKNOWN_UNIT, Waveform

#: File stem -> the role of its trace for the point it belongs to.
#:
#: The first six are the bipolar export: the roving trace, its two unipoles
#: and the references. The last five were seen in an omnipolar (HD grid)
#: export, which writes the roving trace as ``Wave_rov`` and beside it the two
#: bipoles and three unipoles of the clique. Their roles are the export's own:
#: each file states ``Wave name:`` in its preamble, and the point table defines
#: ``pp_Valong`` / ``pp_Vacross`` as the peak-to-peak of the "along" and
#: "across" bipole and names the clique's corner, along-spline and
#: across-spline electrode per point. Checked on that export: the peak-to-peak
#: of ``Wave_bi_along`` within the curtains is ``pp_Valong`` within 0.005 at
#: 93.1 % of 6 024 points (the crossed pairing: 6.2 %), ``Wave_bi_across`` and
#: ``pp_Vacross`` at 91.8 %, and the trace of each ``Wave_uni_*`` row is the
#: electrode the table names for that point in 6 024 of 6 024 rows.
#:
#: The clique roles are stored under their own names. They are not mapped onto
#: ``unipolar_1`` / ``unipolar_2``: which of three electrodes would be "the"
#: two unipoles of an omnipolar point is not something the export says.
DXL_SIGNAL_ROLES: dict[str, str] = {
    "wave_rov": "bipolar",
    "wave_uni_distal": "unipolar_1",
    "wave_uni_proximal": "unipolar_2",
    "wave_refs": "reference",
    "wave_ref": "reference",
    "wave_refs2": "reference_2",
    "wave_bi_along": "bipolar_along",
    "wave_bi_across": "bipolar_across",
    "wave_uni_corner": "unipolar_corner",
    "wave_uni_along": "unipolar_along",
    "wave_uni_across": "unipolar_across",
}


def dxl_signal_role(name: str) -> str:
    """The role of a DxL signal file, from its name; ``unknown`` if not listed."""
    stem = Path(name).stem.casefold()
    return DXL_SIGNAL_ROLES.get(stem, "ecg" if stem.startswith("wave_ecg") else "unknown")


@dataclass
class DxlSignalReport:
    """What happened to the rows of one DxL signal file."""

    name: str = ""
    role: str = ""
    #: Samples per row as the header declares them; ``0`` when the file says
    #: it exported none.
    declared_samples: int | None = None
    #: Non-empty data rows.
    rows: int = 0
    imported: int = 0
    #: Imported rows holding fewer samples than declared: ``{samples: rows}``.
    short_rows: dict[int, int] = field(default_factory=dict)
    #: Rows that could not be imported: ``{reason: rows}``.
    skipped: dict[str, int] = field(default_factory=dict)

    @property
    def n_short(self) -> int:
        return sum(self.short_rows.values())

    @property
    def n_skipped(self) -> int:
        return sum(self.skipped.values())

    def message(self) -> str | None:
        """One line for a log or a plan, or ``None`` when every row was as declared."""
        parts = []
        if self.short_rows:
            lengths = ", ".join(f"{rows} with {n}" for n, rows in sorted(self.short_rows.items()))
            parts.append(
                f"{self.n_short} of {self.rows} rows hold fewer samples than the "
                f"{self.declared_samples} declared ({lengths}); "
                "such a row is imported with the samples it has"
            )
        if self.skipped:
            reasons = ", ".join(f"{rows} {reason}" for reason, rows in sorted(self.skipped.items()))
            parts.append(f"{self.n_skipped} of {self.rows} rows not imported ({reasons})")
        return f"{Path(self.name).name}: " + "; ".join(parts) if parts else None


@dataclass
class _Layout:
    rate: float
    columns: dict[str, int]
    first: int  # index of sample column "0"
    n_samples: int


def _split(line: str) -> list[str]:
    """One CSV row. Quoting is rare in these files and costly to parse, so the
    csv module is only used for a line that contains a quote."""
    if '"' in line:
        return next(csv.reader([line]), [])
    return line.split(",")


def _lines(data):
    """The text lines of ``data``, one at a time.

    ``data`` is bytes, text or an open binary stream. A file of 6 024 rows of
    2 001 samples is 90 MB; read through ``csv.reader`` in one piece it took
    1.6 GB of memory. Nothing here holds more than the input and one line.
    """
    if isinstance(data, str):
        data = io.StringIO(data)
    elif isinstance(data, bytes | bytearray):
        data = io.BytesIO(data)
    for line in data:
        yield line.decode("utf-8", "replace") if isinstance(line, bytes) else line


def _layout(lines, name: str) -> _Layout | None:
    """Read the preamble and header; ``None`` if the file exports no samples.

    Everything that makes the *file* unreadable is raised here, before a row
    has been yielded — and therefore before a caller has stored one.
    """
    rate = None
    exported_samples = None
    header = None
    for line in lines:
        row = _split(line.rstrip("\r\n"))
        if not row:
            continue
        key = row[0].strip()
        folded = key.casefold()
        if folded == "sample rate:" and len(row) > 1:
            rate = float(row[1])
        elif folded == "waveform samples exported:" and len(row) > 1:
            exported_samples = int(row[1])
        elif key == "Trace":
            header = [c.strip() for c in row]
            break
    if exported_samples == 0:
        return None  # explicit vendor declaration: this reference was not recorded
    if rate is None or not np.isfinite(rate) or rate <= 0:
        raise ValueError(f"{name}: missing/invalid DxL sample rate")
    if header is None:
        raise ValueError(f"{name}: no DxL Trace header")
    columns = {c: i for i, c in enumerate(header)}
    first = columns.get("0")
    if first is None:
        raise ValueError(f"{name}: no zero-based sample columns")
    sample_columns = header[first:]
    if sample_columns and not sample_columns[-1]:
        sample_columns = sample_columns[:-1]
    if sample_columns != [str(i) for i in range(len(sample_columns))]:
        raise ValueError(f"{name}: non-contiguous sample columns")
    if exported_samples is not None and exported_samples != len(sample_columns):
        raise ValueError(f"{name}: sample count differs from declared number")
    return _Layout(rate, columns, first, len(sample_columns))


def _samples(cells: list[str]) -> np.ndarray:
    """Cells -> floats; an empty cell inside the row is a missing sample (NaN)."""
    try:
        return np.array(cells, dtype=float)
    except ValueError:
        return np.array([float(x) if x.strip() else np.nan for x in cells])


#: Appended to the two errors of the strict form, so that the way to the
#: tolerant one is in the message and not only in the documentation.
_STRICT_HINT = "; pass report=DxlSignalReport() to import such rows and count them"


def iter_dxl_waveforms(data, name: str, report: DxlSignalReport | None = None):
    """Yield ``(row number, waveform, point id)`` for each row of a DxL signal file.

    :param data: The file as bytes, text or an open binary stream.
    :param report: Filled in while iterating. With a report, a row shorter than
        declared is imported with the samples it has and counted, and a row
        that cannot be read at all (no sample, a cell that is not a number) is
        counted and left out. Without one — the default — either raises
        ``ValueError`` and the message names this argument: the caller would
        have nowhere to put the count.
    :raises ValueError: for a file whose header cannot be read (with or
        without a report), and without a report for the first short or
        unreadable row.
    """
    lines = _lines(data)
    role = dxl_signal_role(name)
    if report is not None:
        report.name, report.role = str(name), role
    layout = _layout(lines, name)
    if layout is None:
        if report is not None:
            report.declared_samples = 0
        return
    if report is not None:
        report.declared_samples = layout.n_samples
    columns, first, declared = layout.columns, layout.first, layout.n_samples

    def skip(reason: str, number: int) -> None:
        if report is None:
            raise ValueError(f"{name}: {reason} in signal row {number}{_STRICT_HINT}")
        report.skipped[reason] = report.skipped.get(reason, 0) + 1

    # Numbered by line under the header, blank ones included: the number is
    # part of the key a window is stored under.
    for number, line in enumerate(lines, start=1):
        row = _split(line.rstrip("\r\n"))
        if row and row[0].strip() == "EOF":
            break
        if not row or not any(c.strip() for c in row):
            continue
        if report is not None:
            report.rows += 1

        cells = row[first : first + declared]
        # A row ends with a separator, so its last cell is empty. Cells that
        # are empty at the end are samples the row does not have; an empty
        # cell further in is a missing value among present ones.
        while cells and not cells[-1].strip():
            cells.pop()
        if len(cells) < declared and report is None:
            raise ValueError(
                f"{name}: truncated signal row {number} "
                f"({len(cells)} of {declared} declared samples){_STRICT_HINT}"
            )
        if not cells:
            skip("without samples", number)
            continue

        def cell(key, row=row):
            j = columns.get(key)
            return row[j].strip() if j is not None and j < len(row) else ""

        try:
            start = float(cell("startTime (abs)"))
            samples = _samples(cells)
            tick = cell("rovTime (wave samples)")
            tick_value = float(tick) if tick else None
        except ValueError:
            skip("with a cell that is not a number", number)
            continue

        point_id = cell("(Point #)")
        # Reference rows identify a freeze group, not necessarily an individual point.
        if role.startswith("reference"):
            point_id = ""
        trace = cell("Trace")
        meta = {
            "format": "ensite_dxl",
            "signal_role": role,
            "point_id": point_id or None,
            "freeze_group": cell("Freeze Grp #"),
            "start_time": start,
            "time_unit": "s",
            "source_folder": str(PurePosixPath(name).parent),
            "source_file": str(name),
        }
        if len(samples) < declared:
            meta["samples_declared"] = declared
            meta["samples_missing_at_end"] = declared - len(samples)
            if report is not None:
                report.short_rows[len(samples)] = report.short_rows.get(len(samples), 0) + 1
        if tick_value is not None and np.isfinite(tick_value) and 0 <= tick_value < len(samples):
            meta["map_sample_zero_based"] = tick_value
        if report is not None:
            report.imported += 1
        yield (
            number,
            Waveform(
                data=samples[:, None],
                channels=[trace],
                units=[UNKNOWN_UNIT],
                sample_rate=layout.rate,
                signal_type="ecg" if role == "ecg" else "egm_" + role,
                time=np.arange(len(samples), dtype=float) / layout.rate,
                meta=meta,
            ),
            point_id or None,
        )


def check_dxl_signal_file(data, name: str) -> None:
    """Raise ``ValueError`` if a DxL signal file cannot be read at all.

    Reads no further than the header row, so an import can check every signal
    file of an export before it stores the first window of any of them.
    """
    _layout(_lines(data), name)


def count_dxl_signal_rows(data, name: str) -> DxlSignalReport:
    """How many rows a DxL signal file has and how many are shorter than declared.

    Counts cells without converting them, so that a plan can state the number
    before anything is imported. A row holding a cell that is not a number is
    only found when :func:`iter_dxl_waveforms` reads it.
    """
    report = DxlSignalReport(name=str(name), role=dxl_signal_role(name))
    lines = _lines(data)
    layout = _layout(lines, name)
    if layout is None:
        report.declared_samples = 0
        return report
    report.declared_samples = layout.n_samples
    for line in lines:
        if line.startswith("EOF"):
            break
        body = line.rstrip(", \t\r\n")  # trailing separators are cells the row does not have
        if not body:
            continue
        cells = len(_split(body)) if '"' in body else body.count(",") + 1
        report.rows += 1
        samples = min(max(cells - layout.first, 0), layout.n_samples)
        if samples == 0:
            report.skipped["without samples"] = report.skipped.get("without samples", 0) + 1
            continue
        report.imported += 1
        if samples < layout.n_samples:
            report.short_rows[samples] = report.short_rows.get(samples, 0) + 1
    return report
