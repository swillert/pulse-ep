# Clinical EnSite X exports: validation with aggregate results

`validate_export.py` takes one EnSite X export (folder or ZIP) and a PostgreSQL
database URL, runs the export through pulse-ep and through a second,
independent reading, and writes one JSON file of aggregates.

The exports themselves are not in this repository and may not be: they are
clinical data used under ethics vote D 418/23 (Kiel). `results/` holds the
JSON files of three exports from one site, console build 6.0.0.683129.

| File | Electrical surface arrays | DIF label | Point table | DxL signal files |
| ---- | ------------------------- | --------- | ----------- | ---------------- |
| `results/export1.json` | 1 | `P-P Voltage (omni)` | 11 tables, DxL file version 11 | 8 |
| `results/export2.json` | 1 | `P-P Voltage (bi)` | 8 tables, DxL file version 11 | none (16 per-timepoint tables) |
| `results/export3.json` | 8 (four maps, bipolar and unipolar each) | `(bi)` ×4, `(uni)` ×4 | none | none |

## Running it

```sh
createdb pulse_clinical_a          # any empty database you may drop
python publication/clinical_ensite/validate_export.py /path/to/export.zip \
    --tag 2 \
    --database-url postgresql://pulse@localhost:5433/pulse_clinical_a \
    --workdir /scratch/clinical_a \
    --out export2.json
```

The database named in the URL is dropped and recreated five times
(`--repeats`), so use one that holds nothing else. The export is read in
place. The script needs the server extras of pulse-ep, `requests`, SciPy and a
PostgreSQL server; R and MATLAB are not used.

## What it does

| Stage | What runs | pulse-ep involved |
| ----- | --------- | ----------------- |
| `raw` | DIF XML read with `xml.etree`, comments by regular expression, DxL tables split by hand | no |
| `numpy` | triangle areas from cross products; face means; half-open bins (legacy), strict bounds on complete faces (OpenEP rule), polygon clipping at the thresholds (contour); the nearest-vertex distance mask by brute force; validity from `Map_status` (codes 0 and 1) | no |
| `memory` | `EnsiteImporter.prepare` / `commit`, `EPMap.calculate_areas_for_intervals` | yes |
| `db` | `pulse-ep-init`, `pulse-ep-import-ensite --dry-run`, `pulse-ep-import-ensite` into an empty schema, five times; wall time and peak resident memory from `wait4` of the import process, started by a bare wrapper interpreter; growth of `pg_total_relation_size` over the public tables | yes |
| `rest` | `pulse-ep-server` on a loopback port; a `requests` session logs in, lists the study and its maps, loads every map (`get_mesh_data?representation=raw`) and posts `calculate_areas_for_intervals` | yes |
| `openep` | `pulse-ep-export-openep` per electrical map, read back with `scipy.io.loadmat`; the interval areas recomputed from the file | yes |
| `signals` | `pulse-ep-import-ensite --clear --waveforms --store-dir …`; rows by signal type and length, rows linked to a map, Parquet files without a database row | yes |
| `scan` | the JSON about to be written is searched for identifiers | no |

Each surface array of the export is matched to the field the service returns
by exact equality of vertices and values, so the comparison does not depend on
names.

## Reading the result

`surfaces[i]` is one `<Map_data>` array.

- `dif_label`, `reader.source`, `client.source`: what the file calls the
  array and what the kind rests on (`kind from DIF label`,
  `kind from file name and DIF label`).
- `map_status_counts`: the console's validity codes, which the export states
  as `0=good, 1=scar (lowV_id), 2=unsampled (beyond InterpDist)`.
  `valid_and_finite`, `median_valid_mV`, `min_valid_mV`, `max_valid_mV`
  describe the vertices with code 0 or 1; `finite_values_at_invalid_vertices`
  counts the numbers the export carries at other vertices;
  `median_all_finite_mV` is the median with those included.
- **The validity rule.** pulse-ep treats a vertex whose code is neither 0 nor 1
  as missing in every computation (`validity_rule` at the top of each file).
  The areas of 0–0.5, 0.5–1.5 and >1.5 mV are therefore given by routes that
  must agree:
    - `areas_cm2_by_route[…].memory` and `.rest`: as served, in this process
      and over HTTP;
    - `areas_cm2_numpy.valid_vertices` (`.numpy` in the table of routes): this
      script's own calculation on the arrays it read from the XML, after
      blanking every vertex whose code is neither 0 nor 1;
    - `openep.areas_cm2_from_the_file`: this script's calculation on the
      geometry and bipolar column of the OpenEP file pulse-ep wrote.
  `area_agreement_max_abs_diff_cm2` holds the largest absolute differences
  between the first three, and `openep.rest_unmasked_vs_areas_from_the_file`
  between the service and the file. The top-level entries
  `area_agreement_all_surfaces_max_abs_diff_cm2` and
  `rest_vs_openep_file_all_surfaces` are the maxima over the export.
- `areas_cm2_numpy.if_status_were_ignored` and
  `effect_of_ignoring_status_cm2`: what the areas would be if every finite
  value counted, as pulse-ep computed them up to 0.6.0, and that minus the
  valid-vertex areas. Nothing served is compared with this block. It is kept
  to state the size of the effect the rule removes.
- `…["5mm"]`: within 5 mm of an acquired position, all table rows that have
  one. `5mm_utilized_points_only` and `5mm_rows_without_position_included`
  are two other position sets, for the size of the difference
  (`effect_on_5mm`). `rule_differences` holds legacy minus OpenEP rule and
  contour minus OpenEP rule. Without a point table the entry says so; the
  service then answers a 5 mm request with the unmasked areas and
  `mask_applied: false`.
- `client.n_valid_as_listed`, `n_status_invalid_as_listed` and the three
  comparisons beside them: what `GET /epmaps/<id>/scalars` reports against
  this script's counts and range of valid vertices
  (`scalar_listing_all_arrays` sums them up). `client.values_max_abs_diff`
  and `status_mask_identical` compare the raw mesh, which returns the values
  as exported and the mask, with the XML.
- `openep`: dimensions of the exported file, the number of finite values in
  the voltage column and whether they lie exactly at the valid vertices.
- `signals_opt_in`: rows by signal type and length, rows linked to a map and
  to the study only (`rows_with_map_id`, `rows_without_map_id`), Parquet files
  without a database row.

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
version 11. None of the ten status arrays contains code 1; that a scar vertex
counts as valid is tested on synthetic files only (`tests/test_validity_rule.py`). The thresholds 0.5 and 1.5 mV are applied to exercise the
calculation; on an omnipolar field in particular they are not a tissue
classification. Timings are from the host named in each file and include
interpreter start. The archived files were written with pulse-ep 0.7.1 (source
tree of commit `4625396`) on macOS (Apple M4), each export unpacked into a
folder; peak resident memory is `ru_maxrss` of the import process, which macOS
reports in bytes and Linux in KiB.
