"""Vendor-neutral per-vertex scalar fields and their physical semantics.

A CARTO or EnSite X mesh carries per-vertex scalar values, but *what* a
value means is decided by the acquisition context, not by a storage slot.
Historically pulse-ep stored the "primary" scalar in ``act_bip[:, 0]`` and
re-derived its meaning heuristically wherever it was read (activation time
vs. pace-mapping score). :class:`ScalarField` makes that meaning explicit:
the **importer declares the ``kind``**, conditioning is applied once at
import, and downstream analysis stays semantics-agnostic.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

# --- controlled vocabulary of physical quantities -------------------------

ACTIVATION_TIME = "activation_time"
PACEMAP_SCORE = "pacemap_score"
VOLTAGE_BIPOLAR = "voltage_bipolar"
VOLTAGE_UNIPOLAR = "voltage_unipolar"
#: bipolar amplitude measured between neighbouring *micro*-electrodes (CARTO
#: "µBi" on OCTARAY / QDOT catheters) — a different quantity from the
#: electrode-pair bipolar voltage, and recorded alongside it.
VOLTAGE_BIPOLAR_MICRO = "voltage_bipolar_micro"
# per-point measurement quantities (shared vocabulary with per-vertex fields)
CONTACT_FORCE = "contact_force"
CORRELATION = "correlation"
SNR = "snr"
IMPEDANCE = "impedance"
#: the annotation offset a map was measured with — a window setting, not a
#: per-point activation (it is frequently constant across a whole export).
ANNOTATION_TIME = "annotation_time"
VOLTAGE_PEAK_NEGATIVE = "voltage_peak_negative"
#: complex fractionated electrogram descriptors (EnSite "CFE", CARTO "CFAE")
CFE_MEAN = "cfe_mean"
CFE_STDDEV = "cfe_stddev"
FRACTIONATION = "fractionation"
PEAK_FREQUENCY = "peak_frequency"
#: the mapping system's own acceptance score for an acquired point
MAP_SCORE = "map_score"
#: a quantity the vendor lexicon does not (yet) recognise. It is imported
#: anyway, under its raw vendor token — see :func:`field_name`.
UNKNOWN = "unknown"

#: How a field's ``kind`` was settled when the export does not name it — the
#: CARTO ``LAT`` slot, which holds an activation time or a pace-match score.
KIND_DECLARED = "declared"
KIND_INFERRED = "inferred"


@dataclass(frozen=True)
class KindSpec:
    """Fixed, vendor-neutral semantics of a scalar ``kind``.

    Only intrinsic properties of the quantity live here — its unit and
    whether it is a relative-comparison measure. Vendor-specific *decoding*
    (sign conventions, export sentinels, detecting which kind a slot holds)
    belongs in that vendor's importer, not here.
    """

    unit: str
    #: a relative-comparison quantity (e.g. pace-map similarity to a
    #: template) — comparing two such maps differs from a voltage delta.
    relative_comparison: bool = False


KIND_SPECS: dict[str, KindSpec] = {
    ACTIVATION_TIME: KindSpec(unit="ms"),
    PACEMAP_SCORE: KindSpec(unit="%", relative_comparison=True),
    VOLTAGE_BIPOLAR: KindSpec(unit="mV"),
    VOLTAGE_UNIPOLAR: KindSpec(unit="mV"),
    VOLTAGE_BIPOLAR_MICRO: KindSpec(unit="mV"),
    CONTACT_FORCE: KindSpec(unit="g"),
    CORRELATION: KindSpec(unit="", relative_comparison=True),
    SNR: KindSpec(unit=""),
    IMPEDANCE: KindSpec(unit="ohm"),
    ANNOTATION_TIME: KindSpec(unit="ms"),
    VOLTAGE_PEAK_NEGATIVE: KindSpec(unit="mV"),
    CFE_MEAN: KindSpec(unit="ms"),
    CFE_STDDEV: KindSpec(unit="ms"),
    FRACTIONATION: KindSpec(unit=""),  # a count of deflections
    PEAK_FREQUENCY: KindSpec(unit="Hz"),
    MAP_SCORE: KindSpec(unit=""),
}


def valid_values(values, status_mask=None) -> np.ndarray:
    """The values of a per-vertex field that an analysis may use.

    **The validity rule, in its one place.** A vertex whose export marks it as
    not carrying a measurement is *missing*, exactly like a NaN: the returned
    array holds NaN there, whatever number the export wrote into the slot. Every
    consumer of a surface field that computes something — interval areas, the
    range and ``n_valid`` of the scalar listing, statistics and reports, map
    comparison, the display mesh, the positional columns of the OpenEP export —
    takes its values from here, so they cannot disagree about which vertices
    count.

    What "marked" means is the importer's business and is stored as the field's
    ``status_mask`` (``True`` = valid): EnSite X writes a ``<Map_status>`` code
    per vertex (:func:`pulse_ep.core.importers.ensite.dif_status_valid`); CARTO
    has no such array and writes a sentinel value instead, which its reader
    turns into NaN at import, so a CARTO field carries no mask and comes back
    unchanged.

    The stored ``values`` are never altered: the raw REST export and
    ``ScalarField.values`` keep the numbers as exported, next to the mask.

    :param values: per-vertex values as stored.
    :param status_mask: per-vertex validity, or ``None`` for a field without one.
    :return: ``values`` itself when there is no mask; otherwise a float copy
        with NaN at every vertex whose mask entry is false.
    :raises ValueError: if the mask does not have one entry per value — which
        vertices are valid is then unknown, and guessing would produce a number.
    """
    if status_mask is None:
        return np.asarray(values)
    mask = np.asarray(status_mask, dtype=bool).ravel()
    out = np.array(values, dtype=float)
    if mask.size != out.size:
        raise ValueError(
            f"status mask has {mask.size} entries for {out.size} values; "
            "the valid vertices cannot be determined"
        )
    out[~mask.reshape(out.shape)] = np.nan
    return out


def default_unit(kind: str) -> str:
    spec = KIND_SPECS.get(kind)
    return spec.unit if spec is not None else ""


def field_name(kind: str, vendor_token: str | None = None) -> str:
    """The canonical name a quantity is registered under.

    **A field is named by what it is.** Asking for a name and asking for a
    kind then become the same question, so CARTO's bipolar voltage answers to
    the same name as EnSite X's and one query spans both vendors. (Historically
    they did not: CARTO wrote ``act``/``vol`` while EnSite X wrote
    ``voltage_bipolar`` — the same quantity under two names, findable by
    neither.)

    A quantity the vendor lexicon does not recognise keeps its raw vendor
    token instead, so it is still imported and still visible for review — a
    closed vocabulary that silently drops the unfamiliar is how whole channels
    go missing.
    """
    if kind and kind != UNKNOWN:
        return kind
    return (vendor_token or "").strip() or UNKNOWN


@dataclass
class ScalarField:
    """A named per-vertex scalar with declared physical meaning.

    Values are stored as-is; conditioning (vendor decode) is the importer's
    responsibility and happens before registration.

    :param values: per-vertex values (1-D), already conditioned.
    :param kind: one of the controlled ``*_TIME`` / ``*_SCORE`` / ``VOLTAGE_*``
        constants — declared by the importer.
    :param unit: physical unit; defaults from the kind.
    :param status_mask: optional per-vertex validity (``True`` = valid), as
        the vendor states it. A vertex with ``False`` is missing for every
        computation, see :func:`valid_values`; its number stays in ``values``.
    :param source: provenance tag (vendor / export version).
    :param kind_basis: how ``kind`` was settled where the export itself does
        not say — :data:`KIND_DECLARED` (the operator stated it at import) or
        :data:`KIND_INFERRED` (decided from the values). ``None`` where the
        export names the quantity, and on fields stored before 0.7.0.
    """

    values: np.ndarray
    kind: str
    unit: str = ""
    status_mask: np.ndarray | None = None
    source: str | None = None
    kind_basis: str | None = None

    def __post_init__(self) -> None:
        self.values = np.asarray(self.values)
        if not self.unit:
            self.unit = default_unit(self.kind)

    def valid_values(self) -> np.ndarray:
        """``values`` with NaN wherever the vendor marks the vertex invalid.

        What every computation reads; see :func:`valid_values` for the rule.
        """
        return valid_values(self.values, self.status_mask)

    @property
    def relative_comparison(self) -> bool:
        spec = KIND_SPECS.get(self.kind)
        return bool(spec.relative_comparison) if spec is not None else False

    def to_dict(self) -> dict:
        """JSON-serialisable form (for the ``scalar_fields`` JSONB column)."""
        mask = self.status_mask
        values = np.asarray(self.values, dtype=float)
        d = {
            # PostgreSQL JSONB rejects NaN/Infinity. JSON null represents a
            # missing numeric value and is restored as NaN when loading.
            "values": np.where(np.isfinite(values), values, None).tolist(),
            "kind": self.kind,
            "unit": self.unit,
            "status_mask": None if mask is None else np.asarray(mask).tolist(),
            "source": self.source,
        }
        if self.kind_basis is not None:
            # Written only where it says something, so fields whose quantity
            # the export names serialise exactly as they did before 0.7.0.
            d["kind_basis"] = self.kind_basis
        return d

    @classmethod
    def from_dict(cls, d: dict) -> ScalarField:
        mask = d.get("status_mask")
        return cls(
            values=np.asarray(d["values"], dtype=float),
            kind=d["kind"],
            unit=d.get("unit", ""),
            status_mask=None if mask is None else np.asarray(mask),
            source=d.get("source"),
            kind_basis=d.get("kind_basis"),
        )
