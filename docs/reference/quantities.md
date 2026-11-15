# Quantities

A value in pulse-ep is stored under the name of the quantity it holds. This
page lists the quantities, says how the quantity of a field is settled at
import, and states where a pace-match score is found — and where a negative
number can still be one.

## Inventory

The controlled vocabulary is `pulse_ep.core.scalar_field.KIND_SPECS`. A field
or point measurement has a `kind` from this list, or `unknown`.

| Kind | Unit | Notes |
| --- | --- | --- |
| `activation_time` | ms | Relative to the map's reference annotation. |
| `pacemap_score` | % | 0–100, larger is the better match. A relative-comparison quantity. |
| `voltage_bipolar` | mV | |
| `voltage_unipolar` | mV | |
| `voltage_bipolar_micro` | mV | CARTO `µBi`. |
| `voltage_peak_negative` | mV | |
| `contact_force` | g | |
| `impedance` | ohm | |
| `annotation_time` | ms | The annotation offset a map was measured with. |
| `cfe_mean`, `cfe_stddev` | ms | |
| `peak_frequency` | Hz | |
| `fractionation`, `map_score`, `snr`, `correlation` | none | |
| `unknown` | none | The export does not say what the values are. The field keeps the vendor's token as its name. |

The unit is a property of the kind. A field of kind `unknown` has no unit, and
an area computed on it is an area between two bare numbers; the area reply
reports `scalar_kind: "unknown"` in that case (see the
[REST reference](rest-api.md#post-calculate_areas_for_intervals)).

## How a kind is settled

- **The export names the quantity.** A CARTO mesh column (`Bipolar`,
  `Unipolar`, `Paso`, `Force`, …) or an EnSite X channel or label is looked up
  in the vendor lexicon (`pulse_ep.core.importers.lexicon`). The field's
  `source` records the column (`carto:Bipolar`) or the importer and label.
  The EnSite X rules are in the [EnSite X guide](../guides/ensite-import.md).
- **The export does not say.** The value is imported under the vendor's token
  with kind `unknown`.
- **The CARTO `LAT` column says one of two things.** It holds an activation
  time, or — CARTO's own convention for pace maps — the pace-match score with
  a negative sign. The export does not state which. pulse-ep settles it once,
  at import, and records how in the field's `kind_basis`:

    | `kind_basis` | Meaning |
    | --- | --- |
    | `declared` | The operator stated the quantity: the *LAT quantity* column of the import review, `carto_primary_kind` in the plan, or `--lat-quantity` on `pulse-ep-import-carto`. |
    | `inferred` | Nobody stated it. The values decided: all finite values in [−100, 0] with at least one negative value → `pacemap_score`, sign reversed; anything else → `activation_time`. |
    | absent / `null` | The export names the quantity itself, or the field was stored before 0.7.0. |

    `kind_basis` is returned by `GET /epmaps/<id>/scalars` for every field and
    is part of each entry of `mesh_data.scalar_fields` in the raw export when it
    is set. The acquisition points of the map follow the decision taken for
    the surface; the basis is recorded on the surface field only.

!!! warning "Limits of the `LAT` decision"

    - An activation map whose times all lie in [−100, 0] ms is imported as a
      pace map unless the operator declares `activation_time`. The import
      review preselects *Infer from sign (ambiguous)*; `--lat-quantity` is
      optional and applies to every map of one command. The import plan is
      prepared without reading the meshes and therefore cannot warn that the
      heuristic will decide; `kind_basis: "inferred"` shows it afterwards.
    - With `pacemap_score` declared, `LAT` values outside [−100, 0] become
      missing. In a named `Paso` column, values outside 0–100 become missing,
      and the sign of the column is reversed when no value is positive and at
      least one is negative.
    - A declaration that reaches no decoded map fails the commit; nothing is
      imported and the job reports the map and study it could not be applied to.
    - Fields stored before 0.7.0 carry no `kind_basis`. Whether their kind was
      declared cannot be read from the database.

## Validity of a vertex

A surface field has a value slot for every vertex of the mesh. Whether the
slot holds a measurement is the vendor's statement, and the two vendors make
it differently.

| Vendor | How an export marks a vertex without a measurement | Stored as |
| --- | --- | --- |
| CARTO | A sentinel value in the mesh column (`-10000`). | NaN in `values`, set by the reader at import. No `status_mask`. |
| EnSite X | A code per vertex in `<Map_status>`, beside a number in `<Map_data>` that is present for every vertex. The export states the codes as `0=good, 1=scar (lowV_id), 2=unsampled (beyond InterpDist)`. | The number as exported in `values`; `status_mask` is `true` for codes 0 and 1 and `false` for every other code. |

Code 1 marks a sampled vertex that the mapping system classifies as low
voltage. It is a measurement and counts. Code 2 marks a vertex farther from
any acquired point than the interpolation distance of the map. Its number is
filled in by the mapping system and does not count.

**One rule, applied in one place**
(`pulse_ep.core.scalar_field.valid_values`): a vertex whose `status_mask`
entry is `false` is missing, exactly like a NaN. Everything that computes on
a surface field reads its values through this rule:

| Consumer | Effect |
| --- | --- |
| `EPMap.get_scalar`, `EPMap.calculate_areas_for_intervals`, `POST /calculate_areas_for_intervals`, MCP `area_of_range` | Under `triangle_mean` a face counts by the mean of its valid vertices. Under `openep` and `piecewise_linear` a face needs three valid vertices. The measurement-distance mask is applied in addition. |
| `GET /epmaps/<id>/scalars`, MCP `map_summary` | `min`, `max` and `n_valid` describe valid vertices. `n_status_invalid` is the number of vertices the status excludes, `null` for a field without a status. |
| Reports (`POST /save_report`) | Areas and the Min, Max, Mean and Std columns. |
| `POST /api/compare` | No difference is reported at a vertex that is invalid in either map. |
| `GET /get_mesh_data` (display representation) and the viewer | Invalid vertices are shown as missing. |
| OpenEP export, positional columns `surface.act_bip` and `surface.uni_imp_frc` | NaN at invalid vertices. An area computed in OpenEP from the exported file and the area returned by the service therefore refer to the same vertices. |

Two places hand out the stored numbers without applying the rule, so that
nothing the vendor exported is hidden:
`GET /get_mesh_data?representation=raw` returns `values` and `status_mask`
of every field and states `"status_mask_applied": false` under `processing`;
`surface.signalMaps` of the OpenEP export carries `map` and `statusMask`.
In Python, `EPMap.resolve_field(name)[1].values` are the numbers as exported
and `.valid_values()` the ones an analysis uses.

!!! note "Maps stored by an earlier release"

    The mask is stored with the field, so the rule applies to EnSite X maps
    already in the database without importing them again: unmasked interval
    areas, `n_valid` and report statistics of a map with unsampled vertices
    change with the upgrade to 0.7.0. Releases up to 0.6.0 built the mask
    from code 0 alone. A vertex with code 1 in a map stored by such a release
    therefore stays invalid until the export is imported again
    (`pulse-ep-import-ensite --clear`); the stored mask no longer says which
    code a `false` entry had. CARTO maps are unaffected: their fields carry no
    mask.

## Pace-match scores

**Read scores from `pacemap_score`.** In every typed place the score is a
positive percentage, 0–100:

| Where | How |
| --- | --- |
| Surface field | `scalar_name=pacemap_score` on `GET /get_mesh_data` and `POST /calculate_areas_for_intervals`; `mesh_data.scalar_fields.pacemap_score.values` in the raw export; `EPMap.get_scalar("pacemap_score")` in Python. |
| Acquisition points | `measurements.pacemap_score` of a point on `GET /epmaps/<id>/points` (a number; the unit is in `units` of the reply); `measurements.pacemap_score.value` of a point in the raw export; `MeasurementPoint.get("pacemap_score")` in Python. |
| Legacy name `act` | `scalar_name=act` resolves to the map's `activation_time` field or, on a pace map, its `pacemap_score` field — positive scores. `scalar_unit` of the reply says which (`ms` or `%`). |
| OpenEP export | `surface.signalMaps` and `electric.signalProps`, with kind and unit. `surface.act_bip(:,1)` and `mapAnnot` are NaN where only a score was measured. |

**A negative number can still be a pace-match score in three places.** They
hold what CARTO exported and are kept as provenance and for the tools that
read them; none of them is typed.

1. **The legacy `act_bip` array, first column.** `EPMap.act_bip[:, 0]` in
   Python, the database column `epmaps.act_bip`, and `mesh_data.act_bip` of the
   raw export (`GET /get_mesh_data?representation=raw`, the MCP tool
   `fetch_map`) are the exported `LAT` column with the missing-value code
   replaced by null. On a CARTO pace map this column holds the scores as
   −100…0. It is the same array for a declared and for an inferred map, and it
   carries no label. `pulse-ep-tag-maps` and the figure generators in
   `pulse_ep.figures` read it with that convention.
2. **Raw point annotations.** `annotations.map − annotations.reference` of a
   measurement point, and the `map_annotation` / `reference_annotation`
   columns of the legacy CARTO point rows (`point_data.legacy_points`), are the
   vendor's values. On a pace map the difference is the negative score, or a
   value that is no score at all (a point annotated in another mode).
3. **Files written by 0.6.0.** OpenEP `.mat` files and JSON exported by 0.6.0
   contain negative scores in `surface.act_bip(:,1)` and in
   `mapAnnot − referenceAnnot`. Export them again to obtain the layout above.

A client that reads `act_bip` or the raw annotations must take the kind from
the map's `carto:LAT` field (`kind` and `kind_basis`) and not from the sign of
the numbers. Moving the scores out of the `act_bip` column needs a schema
migration together with the tools named above; it is not part of 0.7.0.
