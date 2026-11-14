# Importing EnSite X studies

How an Abbott EnSite X export is decoded, what pulse-ep takes
from it, and how to drive the import — by command line or through the
browser review queue.

## What an export contains

An EnSite X export is a folder (or ZIP of one) of `SJM_DIF_5.0` XML meshes
and DxL CSV tables. pulse-ep reads these:

| File | What it becomes |
| ---- | --------------- |
| `Contact_Mapping_Model*.xml` | An EP map: geometry plus its per-vertex field (see [What the surface field is](#what-the-surface-field-is)). |
| `Model_Groups.xml` | Chamber shells, as geometry-only anatomy maps. |
| `difNNN.xml` | The CT segmentation — endocardium, wall-thickness shells, channels, fat infiltration — likewise as anatomy maps. |
| `Contact_Mapping/Map_*.csv` | The map's measurement points, one DxL channel per file. |
| `AutoMark_Data.csv`, `Duo_AutoMarksSummaryList*.csv`, `Lesions.csv`, `Labels.csv` | Placed points: ablations, PFA applications, markers and labels. |
| `*Waveforms*.csv`, `*ECG*.csv` | Continuous signal traces — **opt-in**, see [Waveforms](#waveforms). |
| `Wave_rov.csv`, `Wave_uni_*.csv`, `Wave_refs*.csv` | DxL signals per point/freeze group, with sample rates and source IDs — **opt-in**. |

Everything else in the export (patch impedance, system configuration,
respiration traces, notebook logs) is deliberately not imported.

!!! note "Filenames are not trustworthy"

    Operators rename maps by hand, so the same map can arrive as
    `…_RVStimPre-unipolar.xml` and `…_RvStimPre-bipolar.xml`, or with a
    typo like `-bpolar`. Grouping is therefore case-insensitive and the
    polarity suffix is matched tolerantly. If a pair still fails to merge,
    the plan says so rather than silently producing two half-maps.

## bipolar and unipolar are one map

A map's bipolar and unipolar exports are separate files that share
identical geometry. pulse-ep merges them into **one** map carrying both
`voltage_bipolar` and `voltage_unipolar`. If the grouped files turn out
not to share vertices, they are kept separate instead of merged blindly.

## What the surface field is

A DIF file stores one number per vertex in `<Map_data>` and no unit. What
the numbers are is stated in two places, and pulse-ep uses only these:

1. **The file name**, when it carries a quantity token or a polarity suffix
   (`…_LAT-bipolar.xml`, `…-unipolar.xml`).
2. **The comment in front of `<Map_data>`**, when the name says nothing. A
   bare `Contact_Mapping_Model.xml` from console build 6.0.0.683129 reads
   `<!-- Data values at each vertex of DxL map P-P Voltage (omni) -->`; that
   label is stored as `voltage_bipolar` in mV and kept verbatim in the
   field's `source`, so the omnipolar origin stays visible.

Labels are matched against a short list in the vendor lexicon
(`ENSITE_DIF_MAP_LABELS`). A label that is not listed, or a file with
neither statement, is imported as `ensite_map_data` with kind `unknown`
and no unit, and the plan carries an issue saying so. The DxL point tables
are not used for this: one map exports a table per channel on the same
geometry, so their presence does not say which channel the surface shows.

`<Map_status>` is kept as a validity mask. In the export's own words the
codes are `0=good, 1=scar (lowV_id), 2=unsampled (beyond InterpDist)`;
only `0` counts as valid.

## Measurement points

A map exports its point set **once per DxL channel** — the same columns
and the same point ids, with only the value column differing. pulse-ep
merges them back into one set of points, each carrying every measurement:

| `Map type:` | Quantity | Unit |
| ----------- | -------- | ---- |
| `PP_bi`, `PP_omni` / `PP_uni` | `voltage_bipolar` / `voltage_unipolar` | mV |
| `LAT` | `activation_time` | ms |
| `Score` | `map_score` | — |
| `CFEmean` | `cfe_mean` | ms |
| `CFEstdDev` | `cfe_stddev` | ms |
| `Fractionation` | `fractionation` | — |
| `PFreq` | `peak_frequency` | Hz |
| `PNeg` | `voltage_peak_negative` | mV |

The suffix after the channel (`_bi`, `_uni`, `_omni`) names the electrogram
the channel was measured on. A channel this list does not cover — `CV`,
`CVConfidence`, `CVEaConfidence` in an omnipolar export — is still imported,
under the export's own column name with kind `unknown`, so nothing is lost
while the vocabulary catches up.

!!! warning "`adjTime` is not activation time"

    The `adjTime (ms)` column records a manual reference-time adjustment.
    It remains available as `annotation_time` and explicitly as
    `annotations.reference_adjustment_ms`. A map's activation time comes
    from the `LAT` channel. Left/right curtains and reference sample ticks
    are stored separately for waveform alignment.

## Waveforms

DxL `Wave_*.csv` files contain one recording per point or freeze group;
continuous `*Waveforms*.csv` files contain sample rows. Both are supported.
DxL point tables without a mesh create a point-only map so its signals can
be retrieved by point ID. No surface is reconstructed for such an export.
Missing or undeclared amplitude units remain `unknown`; see the
[OpenEP guide](openep.md) for optional calibration and signal export.

Signal traces are **off by default** — they can be larger than the rest
of the export combined. Turn them on explicitly and say where to put
them; they are stored as Parquet outside the database, with only a
reference row in it.

```bash
pulse-ep-import-ensite -i /path/to/export.zip \
    --waveforms --store-dir /var/pulse/waveforms
```

For the [import queue](#the-import-queue), the store location comes from
`PULSE_EP_WAVEFORM_STORE_DIR` instead. Selecting waveforms with no store
configured fails the job **before** anything is written, rather than
quietly dropping the signals.

## Command-line import

```bash
# 1. See what would happen. Writes nothing.
pulse-ep-import-ensite -i /path/to/export.zip --dry-run

# 2. Import it.
pulse-ep-import-ensite -i /path/to/export.zip

# 3. Re-import a study that is already in the database.
pulse-ep-import-ensite -i /path/to/export.zip --clear
```

The input may be a folder or a ZIP. Imports are idempotent by the
export's study GUID: running the same import twice does nothing the
second time unless `--clear` is given.

A dry run prints the plan:

```
study 00000000-0000-4000-8000-000000000001  (vendor=ensite)
  map Contact_Mapping_Model  verts=65739  fields=['voltage_bipolar']  point-files=8
  waveforms: 6 files ~3.3 MB (include=False)
```

Read it before importing an export from a site you have not seen before:
the map count, the vertex counts, the number of point files and any
`issues=[…]` are exactly what the importer will act on.

## The import queue

The import queue supports a review workflow through `/import`:

```
detected → needs_review → importing → done | error
```

1. Copy or upload the export folder/ZIP into `PULSE_EP_DROP_DIR`.
2. The watcher picks it up **once it is quiescent** — either a sibling
   `<name>.done` marker exists, or nothing has changed for a grace
   period — so a still-uploading multi-gigabyte export is never grabbed
   half-written.
3. Open the review UI at `/import`, check the proposed plan, adjust the
   selections, and commit.

Committing is idempotent by study identity, so rescanning a drop
directory cannot create duplicates.

The same lifecycle is available over REST — see
[`/api/import-jobs`](../reference/rest-api.md#import-queue).

## Comparing two maps

Because EnSite X often exports several map runs over one identical mesh
(a pre-map and a remap, say), a delta between them is directly
meaningful:

```bash
curl -s -X POST "$PULSE_EP_BASE_URL/api/compare" \
    -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
    -d '{"map_a_id": 12, "map_b_id": 13,
         "scalar_name": "voltage_bipolar", "metric": "geodesic"}'
```

Use `euclidean` when the meshes are the same or nearly so, and
`geodesic` when they differ — the latter measures along the surface and
so will not match across a wall or fold that is close in space but far
along tissue.

## See also

- [CARTO import guide](carto-import.md) — the other supported vendor.
- [Command-line tools](../reference/cli.md#pulse-ep-import-ensite)
- [Configuration](../getting-started/configuration.md) —
  `PULSE_EP_DROP_DIR`, `PULSE_EP_WAVEFORM_STORE_DIR`.
- [Data model](../reference/data-model.md) — how scalar fields,
  measurement points and placed points are stored.
