# Importing CARTO 3 studies

pulse-ep reads Biosense Webster CARTO 3 study exports containing a study
catalogue, anatomical meshes and per-point files. Keep the export's directory
structure and related files together; a mesh alone does not contain all
acquisition measurements or signal references.

## What is imported

- The study XML identifies maps, reported point counts, acquisition coordinates
  and point tags.
- `.mesh` files provide geometry and named per-vertex quantities. The importer
  removes unused vertices and triangles and conditions missing-value sentinels.
- Per-point XML and electrode-position files provide available point measurements,
  channel assignments, timing annotations and catheter electrode coordinates.
- Per-point ECG text exports can be imported separately as Parquet signals.
- VisiTag files can be selected in the review workflow, but their parser remains
  unverified against a real VisiTag export.

This is a structured research import, not a lossless copy of every vendor file.
The raw API returns the stored, importer-conditioned data. Coordinates and
stored triangle areas use mm and mm²; area calculations return cm².

## Command-line import

From a configured installation with PostgreSQL running:

```bash
pulse-ep-import-carto -i /path/to/carto-export.zip --dry-run
pulse-ep-import-carto -i /path/to/carto-export.zip --progress
```

Input may be a directory, ZIP or 7-Zip archive. Detection uses archive content,
so a 7-Zip file named `.zip` is supported with the `sevenzip` extra installed.
The dry run discovers studies and lists candidate maps and point counts. It
neither writes the database nor fully validates every mesh and recording.

Maps with fewer than five reported points are skipped by this command; it has
no option to include them. To import such a map — an anatomy shell without
points, for example — use the [import queue](#review-through-the-import-queue)
and select it. Restrict map names with a case-insensitive regular expression:

```bash
pulse-ep-import-carto -i /path/to/unpacked-export --map-filter 'PaceMap|LAT'
```

`--pattern` changes the study-XML discovery pattern; `--no-recursive` disables
recursive discovery. Use `--help` for the complete command options.

Existing map names in the same identified study are skipped. CARTO study
identity includes source-path context, so repeated imports from temporary
archive-extraction directories need not resolve to the same study. For repeat
imports, unpack once into a fixed directory and keep that path stable.

**`--clear` drops and recreates all application tables**, including users,
reports and studies from both vendors. It is a whole-database reset, not a
single-study replacement option. It does not remove external Parquet files.

## Named quantities and interpretation

Populated columns such as `Bipolar`, `Unipolar` and `Paso` become named fields
with units and source-column provenance. Unknown populated columns retain
the vendor token and kind `unknown`; entirely missing columns are omitted.
Values whose absolute magnitude reaches the CARTO missing-data sentinel are excluded.

The overloaded `LAT` column needs special care. The reader infers a
pace-mapping score when all valid LAT values lie in [-100, 0], with at least
one negative value, and changes its sign. Values outside that range retain
the activation-time interpretation, including entirely negative times. An explicit score
column such as `Paso` is identified separately. An activation map
whose times all lie in [-100, 0] can still be ambiguous. Check the quantity,
sign and source provenance against the acquisition system before analysis.
Shared field names do not validate a map's clinical interpretation.

The stored field records how the decision was taken: `kind_basis` is
`declared` when the quantity was stated at import and `inferred` when the
values decided. `GET /epmaps/<id>/scalars` returns it; see
[Quantities](../reference/quantities.md#how-a-kind-is-settled) for the rule,
its limits and where the exported negative values remain visible.

In a reviewed import, select the LAT quantity separately for each map.
Choose activation time when the protocol measured physiological timing, even
if all values fall between −100 and 0 ms. Choose pace-match percentage for
a protocol that wrote a negative score into LAT. The corresponding point
annotations follow the same choice. On the command line, apply
`--lat-quantity activation_time` or `--lat-quantity pacemap_score` to a
known homogeneous subset selected with `--map-filter`. The automatic mode
retains the sign heuristic for older workflows. The named Paso channel is
independent of this choice.

## Surfaces without measurement columns

A mesh that declares `NumVertexColors = 0` carries geometry and, where
present, per-vertex flags (`EML`, `SCAR`), but no measurement. It is imported
as a surface: `scalar_fields` holds only flags that mark at least one vertex,
`act_bip` is null, and no measurement field is created. Geometry, raw and
OpenEP exports of such a map work; `POST /calculate_areas_for_intervals`
answers 400 ("This map has no scalar fields for interval area analysis") and
`pulse-ep-tag-maps` reports "no act_bip data". Release 0.6.0 rejected these
files.

What is and is not supported:

| Case | Result |
| --- | --- |
| Colourless mesh, map with five or more points | Imported by `pulse-ep-import-carto` and by the import queue. |
| Colourless mesh, map with fewer than five points (including none) | Proposed unselected in the import plan with the issue "only N points — skipped unless selected". Imported through the queue when the reviewer selects it; a map without points needs no point catalogue file. Not imported by `pulse-ep-import-carto`. |
| Header announces colours, colour section missing | Rejected ("Section name [VerticesColorsSection] not found"). |
| Header says `0`, a colour section is present anyway | Read as geometry; the section is ignored without a message. |

These cases are tested on synthetic meshes
(`tests/test_carto_plan_commit.py`, `tests/test_native_surfaces_r1.py`). The
file audit of clinical exports (`tools/audit_native_surfaces.py`) exercises the
mesh reader, not the import into a database.

## Optional signals

```bash
pulse-ep-import-carto -i /path/to/unpacked-export \
  --waveforms --store-dir /var/pulse/waveforms
```

`--waveforms` requires `--store-dir`. The importer applies the exported gain
and retains available sampling, channel and annotation metadata. Signals are
stored outside PostgreSQL; database rows link them to their source points.
Set `PULSE_EP_WAVEFORM_STORE_DIR` on the service to the same directory so that
clients can download them. Back up both the database and this store.

See the [point-linked waveform example](https://github.com/swillert/pulse-ep/blob/main/examples/python/README.md).

## Review through the import queue

1. Copy a complete export folder or archive to `PULSE_EP_DROP_DIR`.
2. Open `/import` and request **Scan drop directory** after the files have
   stopped changing for at least five seconds.
3. Prepare the job, inspect its study and map selection, then commit it.

The selection is what gets imported: a map below the five-point threshold is
proposed unselected and imported when selected. A *LAT quantity* declared for
a map that the commit cannot decode under the planned study and map name
fails the job with a message naming that map; nothing is written. A selected
map without such a declaration that fails to decode is skipped with a message
in the server log, and the job still completes — check the imported study
against the plan.

The CARTO preparation step reads the study catalogue. Unlike EnSite X
preparation, it does not decode mesh fields in advance; an import plan is
not a complete validation of all export contents. Waveforms are opt-in and
require `PULSE_EP_WAVEFORM_STORE_DIR` on the service. The scanner runs on
request, not as an unattended background daemon.

Python applications use the same `prepare_plan` / `commit_plan` interface.
Avoid concurrent imports of the same study; study-name uniqueness is checked
by application code rather than a database constraint.

## Distributable example

```bash
pulse-ep-import-carto -i tests/fixtures/synthetic/carto/synthetic_study --dry-run
pulse-ep-import-carto -i tests/fixtures/synthetic/carto/synthetic_study
```

This fixture contains 962 vertices, 1,920 triangles and 64 measurement points.
Its geometry and values are generated, and it contains no clinical recordings.
See the [fixture scope](https://github.com/swillert/pulse-ep/blob/main/tests/fixtures/synthetic/README.md),
[EnSite X guide](ensite-import.md) and [REST API reference](../reference/rest-api.md).
