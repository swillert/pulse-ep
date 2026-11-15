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
| `Wave_rov.csv`, `Wave_uni_*.csv`, `Wave_bi_*.csv`, `Wave_refs*.csv` | DxL signals per point/freeze group, with sample rates and source IDs — **opt-in**. |

Everything else in the export (patch impedance, system configuration,
respiration traces, notebook logs, and `MapPointLocations.csv`, the location
samples of each point) is not imported.

!!! note "Filenames are not trustworthy"

    Operators rename maps by hand, so the two files of one map can differ
    in capitalisation (`…_PaceSite-unipolar.xml`, `…_Pacesite-bipolar.xml`)
    or carry a typo like `-bpolar`. Grouping is therefore case-insensitive and the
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
   (`…_LAT-bipolar.xml`, `…-unipolar.xml`). An operator types it at export.
2. **The comment in front of `<Map_data>`**, which the console writes:
   `<!-- Data values at each vertex of DxL map P-P Voltage (bi) -->`.

Each statement is resolved on its own, the label against a short list in the
vendor lexicon (`ENSITE_DIF_MAP_LABELS`), and the two are then compared:

| File name says | Label says | Field |
| -------------- | ---------- | ----- |
| a quantity | the same quantity | that quantity |
| a quantity | nothing, or a label not in the list | the name's quantity |
| nothing (`Contact_Mapping_Model.xml`) | a listed quantity | the label's quantity |
| nothing | nothing, or a label not in the list | `ensite_map_data`, kind `unknown`, no unit |
| a quantity | a different quantity | `ensite_map_data`, kind `unknown`, no unit |

In the last two cases the plan carries an issue. When name and label
contradict each other one of them is wrong and the file does not say which,
so neither is used: an untyped field gives no thresholded area until someone
has looked, a mislabelled one gives a number that looks right. The array
itself is always imported.

The list holds the three labels found in the ten `Contact_Mapping_Model*.xml`
files of three clinical exports from console build 6.0.0.683129:

| Label | Stored as | Files | Checked against |
| ----- | --------- | ----- | --------------- |
| `DxL map P-P Voltage (omni)` | `voltage_bipolar`, mV | 1 | `P-P` of `Map_PP_omni.csv` at 21 of 21 vertices lying on a utilised point |
| `DxL map P-P Voltage (bi)` | `voltage_bipolar`, mV | 5 | `P-P` of `Map_PP_bi.csv` at 15 of 15 such vertices (one file); the `bi` suffix of the name (four files) |
| `DxL map P-P Voltage (uni)` | `voltage_unipolar`, mV | 4 | the `uni` suffix of the name; that export has no point table |

The label and what the kind rests on are kept in the field's `source`
(`ensite/6.0.0.683129 [DIF: DxL map P-P Voltage (omni); kind from DIF label]`),
so the omnipolar origin stays visible beside the coarser kind. The DxL point
tables are not used for typing: one map exports a table per channel on the
same geometry, so their presence does not say which channel the surface shows.

### Which vertices count: `<Map_status>`

A DIF file writes a number for every vertex of the surface and says in
`<Map_status>` which of them are measurements. In the export's own words the
codes are `0=good, 1=scar (lowV_id), 2=unsampled (beyond InterpDist)`.

| Code | Meaning | In pulse-ep |
| ---- | ------- | ----------- |
| 0 | sampled | valid |
| 1 | sampled, classified as low voltage by the mapping system | valid |
| 2 | farther from every acquired point than the interpolation distance; the value is filled in | missing |
| any other | not defined by the exports seen so far | missing |

The codes become the field's `status_mask` (`true` = valid). The numbers of
`<Map_data>` are stored as exported, for every vertex. **A vertex with a
`false` mask entry is missing, like a NaN, in everything pulse-ep computes**:
interval areas (in Python, over REST, through MCP and in reports), the range
and `n_valid` of `GET /epmaps/<id>/scalars`, map comparison, the display mesh
and the positional columns of the OpenEP export. The rule is in one function,
`pulse_ep.core.scalar_field.valid_values`; the reference is
[Validity of a vertex](../reference/quantities.md#validity-of-a-vertex).

Why it matters: an unsampled vertex carries a finite value. In one clinical
export 33,479 of 65,739 vertices were unsampled. Counting them, as releases
up to 0.6.0 did in the area calculation, attributes to a voltage band the
area of surface the catheter did not reach.

What still returns the exported numbers: the raw mesh
(`GET /get_mesh_data?representation=raw`: `values` and `status_mask` per
field, `processing.status_mask_applied: false`) and `surface.signalMaps` of
the OpenEP export (`map` and `statusMask`).

Two limits. No clinical export examined so far contains code 1; its handling
is tested on synthetic files only. Releases up to 0.6.0 stored the mask from
code 0 alone, so a map imported by such a release treats code 1 as missing
until it is imported again with `--clear`; code 2 is handled correctly from
the stored mask without a new import.

CARTO has no status array. Its mesh columns mark a vertex without a datum by
the value `-10000`, which the CARTO reader turns into NaN at import. A CARTO
field therefore carries no mask, and nothing changes for it.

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

Every table row with a position becomes a point. The table also flags each
point as `utilized` — displayed, not a duplicate of a nearby point, and within
the projection distances — and the console computes its map from those. pulse-ep
does not read the flag: the measurement-distance mask asks where the chamber
was sampled, and a duplicate is a sample. The choice is not always small. On
one clinical map 2,603 of 6,023 located rows were utilised, and masking at
5 mm by utilised points only would have kept 9,269 instead of 9,315 of 13,518
vertices. On another, 676 of 3,282 were utilised, and it would have kept 21,892
instead of 24,207 of 65,739; some of its unused points lay up to 19.8 mm from
any used one.

A row for which the system recorded no location has roving electrode, surface
projection and normal all at exactly `0`. Such a row is not imported as a
point — read as coordinates it would sit at the origin of the tracking frame
and count as a measured site there — and the plan states how many there are
(`24 of 3306 point rows have no recorded position …`).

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

Each DxL file holds one trace per point, and its name says which:

| File | `signal_type` | Trace |
| ---- | ------------- | ----- |
| `Wave_rov` | `egm_bipolar` | the roving trace of the point (omnipolar in an `_omni` map) |
| `Wave_uni_distal`, `Wave_uni_proximal` | `egm_unipolar_1`, `egm_unipolar_2` | the two unipoles of a bipolar point |
| `Wave_bi_along`, `Wave_bi_across` | `egm_bipolar_along`, `egm_bipolar_across` | the two bipoles of an omnipolar clique |
| `Wave_uni_corner`, `Wave_uni_along`, `Wave_uni_across` | `egm_unipolar_corner`, … | its three electrodes |
| `Wave_refs`, `Wave_refs2` | `egm_reference`, `egm_reference_2` | the reference of a freeze group |

The clique traces are stored under their own names and are not placed in the
two unipolar slots of an OpenEP file. Any other `Wave_*.csv` is stored as
`egm_unknown`.

**Rows shorter than declared.** A DxL signal file declares one sample count.
In a clinical export declaring 2,001 samples, the rows of one freeze group of
191 held 1,986 — 28 to 36 of 6,024 rows per file, the last 7.5 ms missing.
Such a row is imported with the samples it has: the stored window has that
length (`n_samples`), and its metadata records `samples_declared` and
`samples_missing_at_end`. Nothing is padded. A row with no sample, or with a
cell that is not a number, is left out. The plan lists the short rows per file
before the import, and the import logs the counts as warnings.

`pulse_ep.core.importers.ensite_signal.iter_dxl_waveforms` does this when it
is given a `DxlSignalReport`, which then holds the counts; every import path
passes one. Called without a report it is strict: the first short or
unreadable row raises `ValueError`, and the message names the argument. There
is no tolerant reading without the count.

**A study and its signals are stored together or not at all.** All signal
files are checked before the first window is written, so a file that cannot
be read stops the import before anything is stored. If the signal stage fails
later — the signal store cannot write, the database refuses the rows — the
Parquet files written so far are removed, and the study, its maps and points
are rolled back. The command exits with the error and the line
`import of … failed: nothing of this study was stored`; in the import queue
the job ends in `error`. No Parquet file is left without a database row and
no study is left without the signals that were asked for. Run the import
again once the cause is removed; `--clear` is not needed.

**Which map a signal belongs to.** A row of a DxL signal file belongs to a
point of the map whose point tables lie in the same folder; it is stored with
that map's id and the point's id. This holds for the command line and for the
import queue (up to 0.6.0 the command line stored every row without a map).
A row is linked to the study only, with no map id, when the export does not
determine the map: a continuous recording, which belongs to no single map; a
DxL signal file whose folder holds the point tables of no map or of more than
one; a map that was not stored under the name the plan gives it (a
bipolar/unipolar pair whose geometries differ is stored as two maps under
their file names); and a map name that two maps of the study share. The
import prints the two counts. For a clinical export with eight DxL signal
files and one model point cloud:
`+ 36336 waveforms -> … (36335 linked to a map, 1 to the study)`.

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

`--clear` removes the stored study before importing. Its signal windows are
files outside the database: they are removed too when `--store-dir` names the
store they are in (with or without `--waveforms`). Without `--store-dir` the
rows are removed, the files stay, and the command says how many.

A dry run prints the plan — here for the synthetic study in
`tests/fixtures/synthetic/ensite`:

```
study synthetic  (vendor=ensite)
  map synthetic map  verts=962  fields=['voltage_bipolar']  point-files=1
  waveforms: 0 files ~0.0 MB (include=False)
dry-run: nothing written
```

Read it before importing an export from a site you have not seen before:
the map count, the vertex counts, the number of point files and any
`issues=[…]` are exactly what the importer will act on. Issues a map can
carry:

- `…: Map_data quantity not identified (file name says nothing, no DIF label); stored as 'ensite_map_data' without a unit`
- `…: file name says voltage_bipolar, DIF label 'DxL map P-P Voltage (uni)' says voltage_unipolar; neither is used — stored as 'ensite_map_data' without a unit`
- `24 of 3306 point rows have no recorded position (roving and surface coordinates all zero); not imported as points`
- `Wave_rov.csv: 33 of 6024 rows hold fewer samples than the 2001 declared (33 with 1986); such a row is imported with the samples it has`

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
