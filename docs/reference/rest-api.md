# REST API reference

The pulse-ep HTTP API exposes everything the bundled viewer (and every
[cross-language example](../examples/index.md)) consumes. All endpoints
except `/login_user`, the static UI routes (`/`, `/login`, `/register`,
`/dashboard`, `/import`) and optional standard-user self-registration require a JWT access token.

Default base URL: `http://127.0.0.1:5000` (configurable via
`PULSE_EP_HOST` / `PULSE_EP_PORT`).

## Authentication

### `POST /login_user`

Exchange username/password for a JWT.

**Request**

```http
POST /login_user
Content-Type: application/json

{ "username": "admin", "password": "…" }
```

**Response**

```json
{ "access_token": "eyJhbGciOiJIUzI1NiI..." }
```

`401 Unauthorized` on bad credentials.

The token carries a `role` claim, and it is enforced: `admin` may do
everything, `user` may read and write, `readonly` is refused on every
endpoint that changes stored state and gets `403` with the role it has and
the roles the endpoint wants. Reads that arrive as `POST` — a filter, an
area integration, a comparison — stay open to `readonly`, because what
decides is what an endpoint does, not the verb it came under.

The token must accompany every subsequent request as
`Authorization: Bearer <token>`. It carries a `role` claim
(`admin` | `user` | `readonly`) and a 15-minute expiry by default
(see Flask-JWT-Extended config in `server/app.py`).

### `POST /register_user`

When `PULSE_EP_ALLOW_SELF_REGISTRATION=0`, all account creation requires an
administrator's token. The endpoint returns HTTP 401 for a missing token
and 403 for a standard or read-only account. This is also the default when the
setting is absent. With self-registration explicitly enabled, visitors may create a standard
`user`. Only an administrator may create an `admin` or `readonly` account.
Use `pulse-ep-create-user` to bootstrap the first administrator.

```http
POST /register_user
Authorization: Bearer <admin-token>
Content-Type: application/json

{ "username": "clinician_01", "password": "…", "role": "user" }
```

`201 Created` on success; `400` for missing fields or an existing username.

## Studies and maps

### `GET /list_studies`

Returns every study in the database.

```json
[
  { "id": 1, "study_name": "Synthetic CARTO", "vendor": "carto" },
  { "id": 2, "study_name": "Synthetic EnSite", "vendor": "ensite" }
]
```

### `GET /list_epmaps_in_study/<study_id>`

```json
[
  { "id": 12, "study_id": 1, "map_name": "LA-pacemap-001", "number_of_points": 142, "measurement_points": 142 },
  { "id": 13, "study_id": 1, "map_name": "LA-pacemap-002", "number_of_points": 167, "measurement_points": 167 }
]
```

`404` if the study does not exist.

### `POST /get_epmaps`

Bulk metadata fetch for a list of map IDs.

```http
POST /get_epmaps
Authorization: Bearer <token>
Content-Type: application/json

{ "epmap_ids": [12, 13, 14] }
```

```json
[
  { "id": 12, "study_id": 1, "study_name": "AF-2024-01", "map_name": "LA-pacemap-001", "number_of_points": 142 },
  …
]
```

### `GET /get_mesh_data`

The workhorse: per-vertex coordinates, triangle connectivity, scalar field,
and the catheter point cloud for one map.

**Query parameters**

| Param         | Type     | Required | Default | Notes                                                         |
| ------------- | -------- | -------- | ------- | ------------------------------------------------------------- |
| `map_id`      | int      | ✓        |         | Database ID of the EP map.                                    |
| `scalar_name` | string | | map primary | Named field; discover choices at `/epmaps/<id>/scalars`. |
| `distance` | float | | `5.0` | Measurement-distance threshold in display mode, in mm; ignored in raw mode. |
| `representation` | string | | `display` | `display` or `raw`; see the complete analysis export below. |

**Response structure** (schematic; `…` denotes array entries)

```text
{
  "scalar_name":                 "voltage_bipolar",
  "scalar_unit":                 "mV",
  "mesh_data": {
    "vertices":                  [[x, y, z], …],
    "faces":                     [[i, j, k], …],
    "scalar_data":               [v, v, null, …],
    "normalized_scalar_data":    [0..1, …]
  },
  "point_data": {
    "coordinates":               [[x, y, z], …],
    "scalar_data":               [v, v, null, …],
    "normalized_scalar_data":    [0..1, …]
  }
}
```

`null` (rendered as `NaN` in numerical clients) marks vertices outside
the `distance` radius and missing point measurements. Indices in
`faces` are zero-based.

`scalar_name` echoes the field that was served — the map's primary field when
the request named none. The legacy CARTO names `act` and `vol` are accepted
and echoed as asked; `scalar_unit` is the unit of the field they resolved to
(`ms` or `%` for `act`, see [Quantities](quantities.md#pace-match-scores)).

### `GET /epmaps/<map_id>/openep`

Returns the stored map in OpenEP's `userdata` layout. Use the MATLAB client
`pe_to_openep(baseURL, token, mapId)` to restore numeric arrays and construct
`surface.triRep` as a MATLAB triangulation.

`include_points` defaults to `1`; `0`, `false` or `no` omits measurement
points and their properties. Surface data remain available. This endpoint
uses the stored geometry and **1-based** triangle indices.

Alongside OpenEP's standard surface columns, `surface.signalMaps` carries
all vertex-aligned named fields and `electric.signalProps` carries all
named point measurements. Records include their declared kind and unit;
surface records also include source and validity mask. Non-finite numeric
values are JSON null. `systemName` identifies the source system.
Pace-match scores are not written into timing slots: where only a score was
measured, `surface.act_bip(:,1)` and `mapAnnot` are missing (NaN in MATLAB,
null in JSON) and the scores, as positive percentages, are in
`surface.signalMaps` and `electric.signalProps` under `pacemap_score`.
Files exported by 0.6.0 used the activation slot with a negative sign; see
[Quantities](quantities.md#pace-match-scores).

`include_signals=1` adds point-linked electrograms, unipoles, reference signals
and available ECG channels from the waveform store; measurement points must
be included. `ecg_channels=V1,V2` selects leads. `signal_scale_to_mv` supplies
an explicit positive calibration for unknown signal units; absent calibration
retains those units as unknown.

`ablation_scope=study` explicitly selects the study's RF markers, or
`ablation_ids=17,18,19` selects placed-point IDs from that study. These options
are mutually exclusive. The default exports no RF markers. Selected RF tags
appear in `rfindex`, with original attributes and selection information in
`pulse_ep`. PFA markers are excluded from RF fields. Manual RF time-series
and VisiTag grid histories are not inferred from summary markers.

`notes` explains missing data and compatibility encodings. See the [OpenEP guide](../guides/openep.md) for
field mappings, examples and validated analysis coverage.
Returns `400` for incompatible options, invalid selection/calibration or mixed
signal sampling rates, `401` without authentication and `404` for an absent map.

## Filtering by attributes

### `POST /epmaps/filter_by_attributes`

Filter maps by the JSONB attributes set by the importer or
`pulse-ep-tag-maps`. The filter is a JSON dict — values are
case-insensitive (`"true"` / `True` are equivalent).

```http
POST /epmaps/filter_by_attributes
Authorization: Bearer <token>
Content-Type: application/json

{ "filters": { "atrium": "LA", "pacemap": true } }
```

```json
{ "map_ids": [12, 13, 14, 15] }
```

If `filters` is empty `{}`, **all** map IDs from `EPMapModel` are returned.

### `POST /epmaps/set_attributes`

Bulk-apply a set of attribute values to a list of map IDs. Admin only.

```http
POST /epmaps/set_attributes
Authorization: Bearer <admin-token>
Content-Type: application/json

{
  "map_ids": [12, 13],
  "attribute_values": { "pacemap": true, "operator": "sw" }
}
```

### `POST /epmaps/get_attributes`

Bulk-fetch attribute dicts for a list of map IDs, optionally restricted
to a subset of attribute names.

```http
POST /epmaps/get_attributes
Authorization: Bearer <token>
Content-Type: application/json

{ "map_ids": [12, 13], "attributes": ["pacemap", "atrium"] }
```

```json
{
  "attributes": {
    "12": { "pacemap": true, "atrium": "LA" },
    "13": { "pacemap": true, "atrium": "LA" }
  }
}
```

### `GET /epmaps/distinct_attributes`

The attribute schema — every known attribute name, its data type, and
its default. Driven by `AttributeMetadata`.

```json
{
  "distinct_attributes": [
    { "name": "pacemap", "type": "boolean", "default_value": false },
    { "name": "atrium",  "type": "string",  "default_value": "" }
  ]
}
```

## Per-interval area integration

### `POST /calculate_areas_for_intervals`

Calculate the area of each interval on the stored surface. This request measures bipolar voltage using contour integration on fully supported triangles within 5 mm of a projected measurement site.

```http
POST /calculate_areas_for_intervals
Authorization: Bearer <token>
Content-Type: application/json

{
  "map_id": 12,
  "scalar_name": "voltage_bipolar",
  "distance": 5.0,
  "method": "piecewise_linear",
  "intervals": [[0.0, 0.5], [0.5, 1.0]]
}
```

The response carries `areas` (cm², in request order), `method` and `distance_threshold_mm`. Set `distance` to `null` to use the unmasked stored field. With an omitted distance, explicit `openep` uses the unmasked field; the other REST modes use the historical 5 mm cutoff. Empty bins return zero.

```json
{
  "areas": [2.5177, 4.0312],
  "area_unit": "cm^2",
  "method": "piecewise_linear",
  "distance_threshold_mm": 5.0,
  "mask_applied": true,
  "scalar_name": "voltage_bipolar",
  "scalar_kind": "voltage_bipolar",
  "scalar_unit": "mV"
}
```

The numbers in this example are illustrative. `scalar_name`, `scalar_kind`
and `scalar_unit` identify the field the request resolved to: the map's
primary field when `scalar_name` was omitted, the stored quantity when a legacy
name (`act`, `vol`) was used. A field of kind `unknown` has no unit; its
bounds are bare numbers. `distance_threshold_mm` repeats the threshold of the
request. `mask_applied` says whether it took effect: it is `false` when
`distance` is `null` and when the map has no measurement positions, in which
case every vertex is evaluated whatever the threshold. These five keys were
added in 0.7.0; `areas`, `method` and `distance_threshold_mm` are unchanged.

`distance` must be a JSON number that is finite and not negative, or `null`.
A string, a boolean or a non-finite value is answered with 400, here and in
`POST /save_report`.

A vertex that the vendor's status marks invalid is missing in this
calculation, with and without the distance mask: on an EnSite X map the
vertices with `Map_status` 2 (unsampled), which carry a number in the export.
`mask_applied` refers to the distance mask only. The rule and its effect on
maps stored by earlier releases are under
[Validity of a vertex](quantities.md#validity-of-a-vertex).



## Colormaps

The viewer's editable colorbar lives here.

### `POST /colormaps` (admin)

Create a colormap. See [Colormaps and reports](../guides/colormaps-and-reports.md)
for the field semantics.

```json
{
  "name": "pacemap_clinical",
  "colors":      ["#3a76ff", "#ffd700", "#e34a33"],
  "intervals":   [50, 85, 100],
  "annotations": ["low", "match", "perfect"],
  "use_gradient": false,
  "is_relative":  false,
  "clipping":     true
}
```

### `GET /colormaps`

List all colormaps.

### `GET /colormaps/<name>`

Fetch one colormap by `name`.

### `PUT /colormaps/<id>` (admin)

Update an existing colormap. Same body shape as `POST`.

### `DELETE /colormaps/<id>` (admin)

Remove a colormap.

## Reports

Async clinical Excel generation.

### `POST /save_report`

```json
{
  "report_name": "AF-2024-01 LA pacemaps",
  "colormap_id": 3,
  "colormap_name": "pacemap_clinical",
  "datatype":    "pacemap_score",
  "method":      "piecewise_linear",
  "distance":    5.0,
  "map_ids":     [12, 13, 14, 15],
  "additional_data": { "indication": "AF redo" }
}
```

Returns `{"message":"Report saved successfully."}` with status 200.
Use `GET /reports` to retrieve the saved report ID. The returned
`additional_data.method` and `additional_data.distance` identify the calculation
the report worker reuses. Omitting `method` retains `triangle_mean` for
existing clients. Omitting `distance` selects 5 mm, except with `openep` where
it selects the full field. Explicit `null` disables the cutoff for any method
and `0` retains only projected measurement vertices on maps with positions.
New reports save the numeric interval boundaries in `area_interval_bounds`.

### `GET /reports`

List all saved reports.

### `DELETE /reports/<report_id>`

Delete the report row. An already generated file is not automatically removed.

### `POST /reports/<report_id>/generate`

Start a background worker that computes the per-map area table and
writes an Excel file to `PULSE_EP_REPORTS_DIR`. Returns `202 Accepted`
immediately.

### `GET /reports/<report_id>/status`

```json
{ "status": "generating", "excel_file": null, "error": null }
```

`status` is one of `generating | ready | error | null` (the last
meaning the report has been saved but `generate` was never called).

### `GET /reports/<report_id>/download`

Stream the generated `.xlsx`. `404` if the report has not been generated
or the file is missing on disk.

## Scalar fields of a map

### `GET /epmaps/<map_id>/scalars`

The quantities this map actually carries. Clients should read the choices
from here rather than assuming any particular field name: the fields
differ per vendor and per map type.

```json
{
  "map_id": 12,
  "primary": "voltage_bipolar",
  "scalars": [
    {"name": "voltage_bipolar", "kind": "voltage_bipolar", "unit": "mV",
     "source": "ensite/6.0.0.683129", "kind_basis": null,
     "min": 0.05, "max": 4.2, "n_valid": 13483, "n_status_invalid": 35},
    {"name": "voltage_unipolar", "kind": "voltage_unipolar", "unit": "mV",
     "source": "ensite/6.0.0.683129", "kind_basis": null,
     "min": 0.4, "max": 11.6, "n_valid": 13483, "n_status_invalid": 35}
  ]
}
```

The values in this example are illustrative. `min`, `max` and `n_valid`
describe the valid vertices of the stored field: those with a finite value
that the vendor's status does not mark invalid.
`n_status_invalid` is the number of vertices the status excludes — on an
EnSite X map the vertices with `Map_status` 2 (unsampled) — and `null` for a
field without a status, as on every CARTO map. See
[Validity of a vertex](quantities.md#validity-of-a-vertex). `kind_basis` is `"declared"`
or `"inferred"` for a field decoded from the CARTO `LAT` column, whose quantity
the export does not state, and `null` otherwise; see
[Quantities](quantities.md#how-a-kind-is-settled).

`primary` names the map's most representative quantity — the one analysis
endpoints use when no `scalar_name` is given. `404` if the map does not
exist.

## Points of a map

### `GET /epmaps/<map_id>/points`

The acquisition points behind a map, with `measurements` flattened to
`{name: value}` and the units stated once for the page.

```json
{
  "map_id": 12, "count": 66, "offset": 0, "returned": 66,
  "units": {"pacemap_score": "%", "voltage_bipolar": "mV"},
  "points": [
    {"point_index": 0, "source_id": "1",
     "position": [-30.996, -14.1332, 104.711],
     "measurements": {"pacemap_score": 96.0, "voltage_bipolar": 196.605},
     "annotations": {"start_time": 13500280, "reference": 2000, "map": 1904,
                     "woi_from": -170, "woi_to": 129},
     "tags": []}
  ]
}
```

`annotations` says where this point's beat sits in the signal recorded for it
— the components its `activation_time` / `pacemap_score` was derived from, and
what tells a client where to look in a downloaded window. A stored waveform
records the same facts under the same names.

`limit` (default 500, `0` = every point) and `offset` page the set. The whole
point set was previously only reachable through
`/get_mesh_data?representation=raw`, which returns the mesh alongside — tens of
thousands of vertices to read a few hundred measurements. `404` if the map
does not exist.

## Signals of a map

### `GET /epmaps/<map_id>/waveforms`

Which signal windows were recorded, without their samples. Listing them was
previously only possible through `/get_mesh_data?representation=raw`, which
drags a whole mesh along to answer "which signals are there".

```json
{
  "map_id": 12,
  "count": 66,
  "waveforms": [
    {"id": 1, "study_id": 3, "map_id": 12, "point_source_id": "1",
     "signal_type": "ecg", "sample_rate": 1000.0,
     "n_samples": 2500, "n_channels": 78,
     "channels": ["M1", "CS1-CS2", "…"],
     "download_url": "/waveforms/1/download"}
  ]
}
```

Rows include the map's own signals and the study-level ones that belong to no
single map. CARTO records one window per acquisition and a multi-electrode
catheter takes several points from it, so **rows can share a `download_url`**:
each row is one point's view of the same stored window. `404` if the map does
not exist.

Which rows are a map's own (`map_id` set) follows from the export. A CARTO
point window and a row of an EnSite X DxL signal file (`Wave_*.csv`) belong to
a point of one map. An EnSite X continuous recording (`*Waveforms*.csv`,
contact force, locations, the model point cloud) belongs to the study and has
`map_id: null`; it is listed under every map of that study. To select the
windows of one acquisition point, filter on `map_id` and `point_source_id`.

## Map comparison

### `POST /api/compare`

Delta of one quantity between two maps (`a − b`), projected onto map A's
geometry. A vertex that is missing in either map — NaN, or marked invalid by
the vendor's status — has no delta.

```json
{
  "map_a_id": 12,
  "map_b_id": 13,
  "scalar_name": "voltage_bipolar",
  "metric": "geodesic",
  "max_distance": 10.0
}
```

| Field          | Default     | Notes                                                        |
| -------------- | ----------- | ------------------------------------------------------------ |
| `map_a_id`     |             | Required. The geometry the result lives on.                  |
| `map_b_id`     |             | Required. The map subtracted from A.                         |
| `scalar_name`  |             | Required. Must exist on both maps.                           |
| `metric`       | `euclidean` | `euclidean` (nearest vertex) or `geodesic` (along A's surface). |
| `max_distance` | none        | Correspondences further than this become `NaN`.              |

Geodesic correspondence first projects B vertices to their nearest A vertices,
then propagates along A. Initial projection can still be wrong near folds.
Both metrics require aligned coordinate frames; neither performs registration.
`geodesic_solver` selects `dijkstra` (default) or `heat`; `include_delta=false`
returns statistics without the per-vertex difference array.

## Import queue

All routes below are under `/api/import-jobs` and are JWT-protected.
GET is available to all roles; mutations require `user` or `admin`.
They drive the lifecycle `detected → needs_review → importing → done |
error`; see the [EnSite X import guide](../guides/ensite-import.md#the-import-queue).

| Method + path                        | Purpose                                                     |
| ------------------------------------ | ----------------------------------------------------------- |
| `GET /api/import-jobs`               | List jobs.                                                  |
| `GET /api/import-jobs/<id>`          | One job, including its full plan.                           |
| `POST /api/import-jobs`              | Enqueue an export by path. Auto-detects the vendor.         |
| `POST /api/import-jobs/scan`         | Scan the drop directory for new bundles.                    |
| `POST /api/import-jobs/<id>/prepare` | Build and save the plan; no study data imported.                          |
| `PATCH /api/import-jobs/<id>/plan`   | Store the reviewer's edited plan.                           |
| `POST /api/import-jobs/<id>/commit`  | Execute the plan and persist.                               |

Committing is idempotent by study identity: a study already in the
database is not written again, and the job points at the existing one.

## Error model

pulse-ep uses standard HTTP status codes:

| Status | Meaning                                                |
| ------ | ------------------------------------------------------ |
| 200    | OK.                                                    |
| 201    | Created (after `POST /register_user`, `POST /colormaps`). |
| 202    | Accepted (async report generation kicked off).         |
| 400    | Bad request — validation failure.                      |
| 401    | Missing or invalid JWT.                                |
| 403    | Authenticated but lacks `role` for this endpoint.      |
| 404    | Study / map / colormap / report not found.             |
| 500    | Unexpected server error.                               |

Handled API errors generally use a JSON `msg` or `error`. Framework-level
errors, unknown routes or unhandled exceptions can return HTML; clients should
check the HTTP status and content type before parsing JSON. Invalid or expired
JWTs can also produce status 422 or 401 depending on the failure.

## Rate limits

There are no built-in rate limits. For production deployments, put pulse-ep
behind a reverse proxy and rate-limit there.

## Versioning

Endpoints are unversioned in the current `0.x` series. Consult the
[Changelog](../changelog.md) when upgrading and pin a release for reproducible
workflows. Raw exports additionally identify their payload schema version.

## See also

- [Cross-language examples](../examples/index.md) — same endpoints,
  called from R / MATLAB / ParaView / Jupyter.
- [Data model](data-model.md) — the database schema the API exposes.
- [Configuration](../getting-started/configuration.md) — `PULSE_EP_*`
  variables that affect HTTP behaviour (CORS, JWT, bcrypt rounds).

### Complete analysis export

`GET /get_mesh_data?map_id=ID&representation=raw` (Bearer authentication)
returns schema version `1.0`. The default `representation=display` preserves
the existing repaired, simplified and distance-masked display response.
Raw mode ignores `distance` and does not repair, simplify, project, normalise
or mask the stored data. `scalar_name` selects the convenience `scalar_data`
array; **all** named fields remain available in `mesh_data.scalar_fields`.

Raw means **stored importer-conditioned data**, not a byte-for-byte vendor
archive: decoding and sentinel handling already performed during import
cannot be undone by this endpoint. Coordinates are in mm, triangle areas
in mm², faces are zero-based, and IEEE non-finite values become JSON `null`
without dropping array positions. Normalised arrays are empty in raw mode.

Raw mode does not apply the vendor's validity status either. `scalar_data`
and `scalar_fields[name].values` are the numbers as exported, including those
at vertices the mapping system marks as unsampled, and
`scalar_fields[name].status_mask` says which vertices are valid.
`processing.status_mask_applied` is `false`. Every computing endpoint applies
the mask; a client that computes on a raw mesh has to apply it itself
([Validity of a vertex](quantities.md#validity-of-a-vertex)).

The response includes:

- `mesh_data`: original vertices/faces, all named scalar values with kind,
  unit, status mask and source, normals, edge flags, stored triangle areas
  (possibly absent), and legacy scalar arrays.
- `point_data`: unprojected acquisition coordinates, open per-point
  measurements with units, electrodes, source IDs/order, and legacy CARTO
  rows including annotations and connector geometry.
- `map`, `study`: identifiers, map attributes and stored study provenance.
- `placed_points`: study-level markers with types and attributes.
- `waveforms`: metadata and authenticated `download_url` for each stored
  map waveform and each study-level waveform. Study-level signals are not
  silently assigned to an individual acquisition point.

`GET /waveforms/ID/download` downloads the original stored Parquet file.
It includes channel/timing metadata and requires `PULSE_EP_WAVEFORM_STORE_DIR`
to point to the same store used at import. Missing files return 404; an
unconfigured store returns 503. Signals not imported are not recoverable
through this API. All endpoints use the existing server authentication model.

For raw exports, the optional `include` parameter selects components on the
server: `mesh`, `fields`, `points`, `markers`, `waveforms`. For example,
`GET /get_mesh_data?map_id=12&representation=raw&include=mesh,fields` returns
geometry and all stored surface fields with map/study metadata. Unselected
point, marker and waveform relations are not loaded. Omitting `include`
preserves the full response; `include=` returns metadata only. Explicit
selections are echoed in `selection.included`, including an empty list.
Unknown component names return 400. `scalar_name` requires `fields`; it
selects the convenient scalar vector, not a subset of the named fields.
Signal samples are always downloaded separately or requested in the OpenEP
export. Component selection limits the response, not every database column
read while constructing a map.

R: `pe_get_mesh(token, id, representation="raw")`; MATLAB:
`pe_get_mesh(baseURL, token, id, "", 5, "raw")`. Both return the complete
response in `mesh$data` / `mesh.data`, with convenience one-based `faces`
for native computations. The nested response retains zero-based faces.
`pe_download_waveform` writes a Parquet file for Arrow/R or MATLAB parquetread.

The [MATLAB toolbox](../guides/matlab.md) adds `pe_load_map` and the optional
`pulseep.Client` wrapper, including server-side component selection.

ParaView: set **Representation** to `raw`. Output port 0 contains the original
surface and all named fields/validity arrays in double precision; port 1
contains acquisition points with their measured fields. Full metadata,
electrode geometry and signal links remain available as JSON in the
`pulse_ep_export_json` FieldData array on both outputs. `display` remains
the default. Signal samples are downloaded separately rather than replicated
inside every mesh response.

### Interval boundary convention

| `method` | Which triangles contribute | Interval rule |
|---|---|---|
| `piecewise_linear` | Area inside the voltage contours of the linear interpolant; all three vertices must be finite. | Includes lower bound; also includes the largest upper bound in the request. |
| `openep` | Full triangle if all three vertices are finite and their mean lies inside the interval. | Both bounds are strict in every interval; a face mean equal to a shared edge contributes to neither bin. |
| `triangle_mean` | Full triangle assigned by the mean of its finite vertices; partly supported faces may contribute. | Same bin edges as `piecewise_linear`. This is the default for requests without a method. |

Overlapping intervals are independent queries. Contour integration implements a piecewise-linear model on the supplied triangles. Subtracting or comparing methods is meaningful only when the surface, scalar units and mask are specified. For native compatibility, use the [OpenEP stored-map example](../guides/openep.md#reproduce-the-stored-map-area-in-pulse-ep).