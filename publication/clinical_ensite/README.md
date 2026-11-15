# Clinical EnSite X exports: validation with aggregate results

`validate_export.py` takes one EnSite X export (folder or ZIP) and a PostgreSQL
database URL, runs the export through pulse-ep and through a second,
independent reading, and writes one JSON file of aggregates.

The exports themselves are not in this repository and may not be: they are
clinical data used under ethics vote D 418/23 (Kiel). `results/` holds the
JSON files of three exports from one site, console build 6.0.0.683129.

| File | Electrical surface arrays | DIF label | Point table | DxL signal files |
| ---- | ------------------------- | --------- | ----------- | ---------------- |
| `results/0831.json` | 1 | `P-P Voltage (omni)` | 11 tables, DxL file version 11 | 8 |
| `results/A.json` | 1 | `P-P Voltage (bi)` | 8 tables, DxL file version 11 | none (16 per-timepoint tables) |
| `results/B.json` | 8 (four maps, bipolar and unipolar each) | `(bi)` ×4, `(uni)` ×4 | none | none |

## Running it

```sh
createdb pulse_clinical_a          # any empty database you may drop
python publication/clinical_ensite/validate_export.py /path/to/export.zip \
    --tag A \
    --database-url postgresql://pulse@localhost:5433/pulse_clinical_a \
    --workdir /scratch/clinical_a \
    --out A.json
```

The database named in the URL is dropped and recreated five times
(`--repeats`), so use one that holds nothing else. The export is read in
place. The script needs the server extras of pulse-ep, `requests`, SciPy and a
PostgreSQL server; R and MATLAB are not used.

## What it does

| Stage | What runs | pulse-ep involved |
| ----- | --------- | ----------------- |
| `raw` | DIF XML read with `xml.etree`, comments by regular expression, DxL tables split by hand | no |
| `numpy` | triangle areas from cross products; face means; half-open bins (legacy), strict bounds on complete faces (OpenEP rule), polygon clipping at the thresholds (contour); the nearest-vertex distance mask by brute force | no |
| `memory` | `EnsiteImporter.prepare` / `commit`, `EPMap.calculate_areas_for_intervals` | yes |
| `db` | `pulse-ep-init`, `pulse-ep-import-ensite --dry-run`, `pulse-ep-import-ensite` into an empty schema, five times; wall time and peak resident memory from `wait4` of the import process, started by a bare wrapper interpreter; growth of `pg_total_relation_size` over the public tables | yes |
| `rest` | `pulse-ep-server` on a loopback port; a `requests` session logs in, lists the study and its maps, loads every map (`get_mesh_data?representation=raw`) and posts `calculate_areas_for_intervals` | yes |
| `openep` | `pulse-ep-export-openep` per electrical map, read back with `scipy.io.loadmat` | yes |
| `signals` | `pulse-ep-import-ensite --clear --waveforms --store-dir …`; rows by signal type and length, Parquet files without a database row | yes |
| `scan` | the JSON about to be written is searched for identifiers | no |

Each surface array of the export is matched to the field the service returns
by exact equality of vertices and values, so the comparison does not depend on
names.

## Reading the result

`surfaces[i]` is one `<Map_data>` array.

- `dif_label`, `reader.source`, `client.source`: what the file calls the
  array and what the kind rests on (`kind from DIF label`,
  `kind from file name and DIF label`).
- `map_status_counts`, `status_0_and_finite`, `median_status_0_mV`: the
  console's validity codes (`0=good, 1=scar (lowV_id), 2=unsampled (beyond
  InterpDist)`).
- `areas_cm2_numpy.as_served`: areas of 0–0.5, 0.5–1.5 and >1.5 mV as pulse-ep
  computes them. Every finite vertex value counts, also at vertices the
  console marks as unsampled.
- `areas_cm2_numpy.status_0_only`: the same after blanking every vertex whose
  status is not 0. Only this script computes it; `calculate_areas_for_intervals`
  does not read `Map_status`.
- `…["5mm"]`: within 5 mm of an acquired position, all table rows that have
  one. `5mm_utilized_points_only` and `5mm_rows_without_position_included`
  are two other position sets, for the size of the difference
  (`effect_on_as_served_5mm`). `rule_differences_as_served` holds legacy minus
  OpenEP rule and contour minus OpenEP rule. Without a point table the entry says so; the
  service then answers a 5 mm request with the unmasked areas and
  `mask_applied: false`.
- `areas_cm2_by_route` and `area_agreement_max_abs_diff_cm2`: the same
  eighteen (or nine) numbers from this script, from pulse-ep in memory and
  from the REST service, and the largest absolute difference between them.
- `openep`: dimensions of the exported file and the number of finite values in
  the voltage column.

Bipolar and omnipolar arrays get areas. A unipolar array gets import, counts
and medians only.

## What is not in the output

No file or folder name, study identifier, map or model name, label text,
coordinate, per-point value, date or clock time. `identifier_scan` in each
result records the search: the GUID pattern, every folder name and every
non-generic file name of the export, the study, segment, directory and
map-name lines of every preamble, label and lesion texts, volume names,
dates, epoch seconds, clock times and file-system paths. The exported OpenEP
files and Parquet copies are deleted by the script; the database is left for
the caller to drop.

## Limits

Three exports, one site, one console build. All point tables are DxL file
version 11. The thresholds 0.5 and 1.5 mV are applied to exercise the
calculation; on an omnipolar field in particular they are not a tissue
classification. Timings are from the host named in each file and include
interpreter start.
