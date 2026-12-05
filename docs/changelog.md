# Changelog

All notable changes to `pulse-ep` are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); the project
follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.7.4] — 2026-12-05

A clean-up of the source tree. No table or column changes; nothing changes in
what an import stores or in what an area, a comparison or an export returns.

### Removed

- `pulse_ep.figures`, four figure generators written for other manuscripts.
  Nothing in the package, the server or the tests used them.

### Changed

- `publication/performance/results/environment.json` gives the checkout and
  the interpreter as `<checkout>` and `<venv>` in place of local paths.
- `.gitlab-ci.yml` is no longer part of the source archive.
- The results under `publication/` are unchanged.

## [0.7.3] — 2026-12-05

The source of this release is that of 0.7.2 with the version number changed:
no file under `src/`, `tools/`, `tests/` or `examples/` differs otherwise, and
no table or column changes. The release replaces the archived benchmark run
and adds a further run on the Windows workstation.

### Changed

- `publication/performance/` holds a new run of `tools/benchmark_native.py`
  (`a5b159d5`), made with the source of tag `v0.7.2` on another host: an AMD
  Ryzen 9 9950X3D workstation, Ubuntu 26.04 under WSL 2, PostgreSQL 16.16 in a
  container, gunicorn with two workers as before. The run archived with 0.7.2
  (`a9232c28`) came from a virtual machine on which other work had disturbed
  earlier runs of the same day; on the new host no measurement started with
  more than 0.016 of the processors busy. Most times are about half those of
  the earlier run. The README there describes host and run.
- `publication/windows_workstation/` describes a run at tag `v0.7.2` on the
  Windows workstation: the suite (919 tests, none skipped), the documented
  example, the R client, the MATLAB toolbox tests, OpenEP, the container image
  and, for the first time on Windows, the ParaView source plugin (ParaView
  6.2.1 with Microsoft MPI).
- The other results under `publication/` are those of 0.7.2 and name that
  version and the commit of their source tree.

### Known limits

Those of 0.7.2. The ParaView plugin has now been loaded on Windows; the check
there covers the two synthetic maps (vertex and triangle counts, rendering),
not the scalar values.

## [0.7.2] — 2026-12-05

No test of the suite is skipped on Windows any more. What made tests skip
there was missing in the software, in the tools or in the test set-up, and is
added. No table or column changes; nothing changes in what an import stores or
in what an area, a comparison or an export returns.

### Added

- **A production server on Windows.** gunicorn does not run on Windows. The
  `server` extra installs waitress there, and
  `python -m waitress --listen=127.0.0.1:5000 --threads=8 pulse_ep.server.app:app`
  starts the service. Under waitress the application refuses to load without a
  configured signing key, as it does under gunicorn: waitress serves from one
  process, and a key that ends with that process would end every session at
  each restart.
- **The settings file is private on Windows.** `pulse-ep-init` removes the
  inherited access-control entries of `.env` and grants access to the current
  account only (`icacls`), where POSIX systems get mode 600. An existing file
  that others can read is tightened in the same way.
- `tools/benchmark_native.py` and `tools/benchmark_scaling.py` run on Windows
  and macOS: resident memory and its peak from `GetProcessMemoryInfo` on
  Windows and from `proc_pidinfo` and `ru_maxrss` on macOS; processor time of
  the host from `GetSystemTimes` and `host_statistics`; the import command is
  measured through the process handle on Windows, in the interpreter that the
  launcher of a virtual environment starts; the request series use waitress
  where gunicorn does not run (`--server`). On Linux the measurement is
  unchanged.

### Fixed

- `tools/benchmark_native.py` passes the generated password of its read-only
  account to `pulse-ep-create-user` as one argument. A generated password that
  began with a hyphen was read as an option, and the run stopped before any
  measurement. No measurement was affected.

### Changed

- Tests: the two benchmark tests and the scaling test run on every platform;
  the test of the settings file checks the access-control entry on Windows;
  the start of the production server without a key is tested with gunicorn
  and waitress (waitress alone on Windows); the ZIP test uses a directory
  junction where the account may not create a symbolic link. The Windows
  job of `.github/workflows/tests.yml` installs an off-screen renderer, so
  the figure tests render there.
- `waitress` is part of the `dev` extra.
- `publication/native_clients/repeat_072/` replaces `repeat_071/`; the results
  under `publication/` were produced again with this release.
  `publication/windows_workstation/` describes the run of this release on the
  Windows workstation.

### Known limits

Those of 0.7.1, with the Windows item changed: waitress is the production
server there, and the settings file is restricted to the account. ParaView was
not run on Windows. The load average does not exist on Windows; the benchmark
records none there. On macOS the peak resident memory of another process (the
server workers) is not available; the benchmark records the current value.

## [0.7.1] — 2026-12-05

Corrections found by installing release 0.7.0 from its archive on a Windows 11
workstation under an ordinary account, and two small ones from the review of
the revised manuscript. No table or column changes; nothing changes in what an
import stores or in what an area, a comparison or an export returns. The
results in `publication/` were produced again with this release.

### Fixed

- A message that contains a character the output encoding lacks no longer ends
  a command. Redirected output on Windows is encoded with the ANSI code page
  (cp1252 on a Western European system), which has no arrow, check mark or
  Greek letter; `publication/make_figures.py` stopped with
  `UnicodeEncodeError` there, and the report export of the server and several
  command-line tools print such characters. They are now written as escape
  sequences when the encoding cannot represent them. UTF-8 output and the
  Windows console are unchanged.
- `pulse-ep-create-user --password-stdin` removes a CR LF line ending, not only
  LF. A password piped from PowerShell into `docker compose exec` was stored
  with a trailing carriage return, so that the password as typed was refused.
- The summary of `tools/benchmark_native.py` takes the storage growth of the
  import command as the median over runs, as it does for the other growth
  figures; it took the median over the distinct values.

### Changed

- The test of the ZIP reader that needs a symbolic link is skipped where the
  account may not create one (Windows without developer mode or administrator
  rights).
- `PyYAML` is part of the `dev` extra; the release-metadata tests no longer
  depend on a package that the documented installation did not include.
- Installation guide: what to do where PowerShell refuses `Activate.ps1`.
- `publication/clinical_ensite/validate_export.py` reports the peak resident
  memory of the import process correctly on macOS, where `ru_maxrss` is in
  bytes and not in KiB.
- `publication/native_clients/repeat_071/` replaces `repeat_070/`: the same
  examples run with this release. `publication/windows_workstation/` describes
  the run on the Windows workstation.

### Known limits

Those of 0.7.0, with one addition to the Windows item: the suite, the
documented example, the MATLAB toolbox tests, the R client and the Docker image
were run on one Windows 11 workstation; ParaView was not.

## [0.7.0] — 2026-12-04

The release that accompanies the revised SoftwareX manuscript. No table or
column changes: `pulse-ep-migrate` on a 0.6.0 database applies nothing, and
stored studies, maps, points and reports are read as they are. Several
defaults change; they are listed under *Changed* and *Security*. Known limits
of this release are collected at the end of the entry.

### Added

- Interval areas take a `method`. `triangle_mean` is the released rule (whole
  faces, mean of the finite vertex values) and stays the default of
  `EPMap.calculate_areas_for_intervals`, `POST /calculate_areas_for_intervals`,
  `POST /save_report`, the MCP tool `area_of_range` and the R and MATLAB
  clients. `piecewise_linear` integrates each band of the linearly interpolated
  field on faces with three finite vertex values. `openep` counts faces with
  three finite vertex values whose mean lies strictly between the bounds, as
  `getLowVoltageArea(…, 'method', 'map')` of openep-core c808521 does. The
  rules are in `pulse_ep.core.surface_area`.
- The measurement-distance mask can be switched off: `distance: null` in the
  two REST bodies, `distance=none` on `GET /get_mesh_data`, `distance=None` in
  Python, `NULL` in R, `NaN` in MATLAB. With `distance` omitted, `openep`
  uses the unmasked field and the other methods keep 5 mm. The area response
  now carries `method` and `distance_threshold_mm` beside `areas`; the clients
  refuse a reply that does not confirm what they asked for.
- `GET /get_mesh_data` returns `scalar_unit`.
- The area reply says what was evaluated: `scalar_name`, `scalar_kind` and
  `scalar_unit` of the field the request resolved to (the map's primary field
  when none was named, the stored quantity behind a legacy name), `mask_applied`
  (false with `distance: null` and on a map without measurement positions,
  which is evaluated whole whatever the threshold) and `area_unit`. Existing
  keys are unchanged. The MCP tool `area_of_range` passes these on; it used to
  return `"scalar_name": null` when no name was given.
- A field decoded from the CARTO `LAT` column records how its quantity was
  settled: `kind_basis` is `declared` when the operator stated it and `inferred`
  when the sign heuristic decided. It is stored with the field, returned by
  `GET /epmaps/<id>/scalars` (null for all other fields) and part of the raw
  export. Fields stored before this release have none.
- The CARTO `LAT` slot can be declared per map as `activation_time` or
  `pacemap_score`: `carto_primary_kind` in the import plan, a column in the
  review page, `--lat-quantity` on `pulse-ep-import-carto` (applies to every
  map the command imports). Undeclared maps keep the sign heuristic.
  Committing a plan fails when a declaration reaches no decoded map — the map
  could not be read, or the plan names its study differently from the
  export: the job ends in `error` with the map and study named, and nothing
  is written.
- CARTO meshes that declare `NumVertexColors = 0` are imported as geometry,
  with their per-vertex flags and without a measurement field; 0.6.0 rejected
  them. `pulse-ep-import-carto` imports such a map when it has at least five
  acquisition points. Through the import queue a map with fewer points, or
  none, is imported when the reviewer selects it (see *Changed*). What is and
  is not supported is listed in the CARTO guide.
- `POST /api/compare` accepts `include_geometry_qc` and then returns
  `geometry_qc`: median, 95th percentile and maximum nearest-vertex distance in
  both directions (`pulse_ep.core.comparison.geometry_distances`).
- Reports store their area method and the interval bounds in effect when they
  were saved (`additional_data.method`, `area_interval_bounds`). The workbook
  has an *Analysis settings* sheet (method, interval rule, cutoff, scalar field
  and unit per map, whether the mask was applied) and an `Error` column.
- MCP `fetch_waveform` and `read_waveform` return the stored per-channel
  `units`; `unit` is set only when all selected channels share one.
- `PULSE_EP_ALLOW_SELF_REGISTRATION` (see *Security*).
- `docs/guides/deployment-checklist.md`: a deployment security checklist —
  what to set, how to verify it, and what the software does not do.
  `docs/reference/quantities.md`: the quantity inventory, how a kind is
  settled, and where a pace-match score is found.
- `tests/test_synthetic_collection_example.py` runs the end-to-end example
  against PostgreSQL when `PULSE_EP_TEST_DATABASE_URL` is set, and compares
  its output with the table in the guide. The example script takes `--out`
  and finds the fixtures relative to its own location.
- `docs/guides/synthetic-study-collection.md` with
  `examples/python/verify_synthetic_collection.py`,
  `tools/audit_native_surfaces.py` and
  `examples/python/compare_interval_methods.py`.
- `tools/benchmark_native.py` and `docs/guides/scaling-benchmark.md`: import,
  storage, memory and response time on a PostgreSQL server.
- Scripts and result files behind the article, under `publication/`:
  `performance/` (the benchmark run), `numerics/` (analytic area and
  correspondence experiments, the comparison with OpenEP on two clinical CARTO
  maps), `clinical_ensite/` (three clinical EnSite X exports),
  `native_clients/` (MATLAB, R and OpenEP runs, the native-surface audits,
  import of the clinical exports), `mcp_evaluation/` (protocol experiment and
  sessions with named models), `linked_analysis/` (a map result joined to a
  table kept outside pulse-ep), `surface_roi/` (voltage in a surface
  neighbourhood of one vertex) and `usage/` (counts of the group's research
  database). Results from clinical exports are aggregates;
  the exports are not distributed.

### Changed

- The browser viewer and reports created in the browser select
  `piecewise_linear`; 0.6.0 used `triangle_mean`. With a relative colormap the
  viewer now sends the colour stops rescaled to the displayed range of the map
  instead of the stops themselves, so the listed areas belong to the colours
  shown. A report created in the browser without a chosen quantity uses each
  map's primary field instead of `act`.
- **A vertex the vendor marks invalid is missing in every computation.**
  EnSite X writes a number for every vertex of a surface and states per vertex
  in `<Map_status>` whether it is a measurement (`0=good, 1=scar (lowV_id),
  2=unsampled (beyond InterpDist)`). Up to 0.6.0 only the OpenEP export used
  that status; interval areas, the range and `n_valid` of
  `GET /epmaps/<id>/scalars`, report statistics, map comparison and the
  display mesh used every finite number. They now treat a vertex with a
  `false` entry in the field's `status_mask` as missing, exactly like a NaN,
  through one function (`pulse_ep.core.scalar_field.valid_values`;
  `EPMap.get_scalar` returns its result). Size of the effect: none on a
  surface whose vertices are all sampled, and none on any CARTO map, whose
  fields carry no status (CARTO marks a missing datum by a sentinel value that
  the reader turns into NaN at import). On an EnSite X surface with unsampled
  vertices, unmasked interval areas, `n_valid`, `max` and report statistics
  lose the contribution of those vertices; where a chamber is mapped in part
  this can be most of the unmasked area of a voltage band. With a
  measurement-distance mask the change is confined to unsampled vertices
  inside the mask. An area computed from the OpenEP file of a map and the
  area returned by the service now refer to the same vertices. The mask is
  stored with the field, so maps already in the database are affected without
  a new import. The stored values are not altered: the raw export
  (`representation=raw`) returns them with `status_mask` and states
  `processing.status_mask_applied: false`; `surface.signalMaps` of the OpenEP
  export is unchanged. `GET /epmaps/<id>/scalars` and the MCP tool
  `map_summary` add `n_status_invalid`. See `docs/reference/quantities.md`,
  *Validity of a vertex*.
- EnSite X `Map_status` code 1 (scar) is a valid vertex; 0.6.0 masked it
  together with code 2 in the stored mask and in the OpenEP export. A map
  stored by an earlier release keeps code 1 masked until its export is
  imported again, because the stored mask does not record the code. No
  clinical export examined for this release contains code 1.
- EnSite X: the quantity of a DIF surface field is taken from the file name
  (a DxL token such as `LAT` or `Score`, or a polarity suffix) and from the
  label the file itself carries in the comment before `<Map_data>` ("Data
  values at each vertex of DxL map …"). Both are read and compared. The labels
  `P-P Voltage (omni)` and `(bi)` map to `voltage_bipolar`, `(uni)` to
  `voltage_unipolar`, in mV; the label and the basis of the kind are kept in
  the field's source. An array that neither identifies, or on which the two
  disagree, is imported as `ensite_map_data` with kind `unknown` and no unit,
  and the import plan reports it; 0.6.0 typed every array without a name token
  as `voltage_bipolar`. `_omni` point tables resolve like `_bi` tables. Maps
  already stored keep their fields. A bipolar/unipolar pair is merged into one
  map only when the triangles agree as well as the vertices.
- EnSite X DxL signal files: a row holding fewer samples than the file
  declares is imported with the samples it has (`n_samples` is its true
  length; the window's metadata records `samples_declared` and
  `samples_missing_at_end`), and the plan and the import report the count per
  file; 0.6.0 stopped the signal import at the first such row. The five
  per-direction files of an omnipolar export (`Wave_bi_along`, `Wave_bi_across`,
  `Wave_uni_corner`, `Wave_uni_along`, `Wave_uni_across`) are stored under
  their own signal types instead of `egm_unknown`. All signal files are
  checked before the first window is written.
- EnSite X point tables: a row whose roving and surface coordinates are all
  zero has no recorded position and is not imported as a point; the plan
  states the number. 0.6.0 imported it as a point at the frame origin, which
  entered the measurement-distance mask.
- An import stores a study and its optional signals together or not at all
  (`pulse-ep-import-ensite --waveforms`, the import queue). 0.6.0 committed
  the study first; when the signal stage then failed, the study stayed
  without signals; in the queue the job ended in `error`, and committing it
  again found the study present and ended in `done`. `persist_study` takes
  `commit=False` for this.
  `pulse-ep-import-ensite` prints the map and points line after the commit
  and adds how many signal rows are linked to a map.
- `pulse-ep-import-ensite --clear` removes the signal files of the study it
  clears when `--store-dir` names their store, with or without `--waveforms`;
  otherwise it says how many files stay. 0.6.0 removed the rows and left the
  files.
- SQLAlchemy is limited to the 2.0 series. Version 2.1 resolves a bare
  `postgresql://` URL to psycopg 3, which is not a dependency, so
  `pulse-ep-init` failed on a fresh install with the documented URL.
- OpenEP export no longer writes pace-match scores into timing slots, which
  0.6.0 introduced: `surface.act_bip(:,1)` and `mapAnnot` are NaN where only a
  score was measured, and the scores are in `surface.signalMaps` and
  `electric.signalProps`. `userdata.pulse_ep.surface_activation_*` is now
  constant (`activation_time`, `identity`, `ms`). `.mat` files and JSON written
  by 0.6.0 keep the negative encoding. The legacy `act_bip` array of a CARTO
  map (database column, raw REST export) is still the exported `LAT` column.
- A named CARTO `Paso` column changes sign when no value is positive and at
  least one is negative; values outside 0–100 become missing.
- A reviewed CARTO import plan is committed as selected. A map below the
  five-point threshold is still proposed unselected (its issue now reads
  "only N points — skipped unless selected"), and selecting it imports it;
  0.6.0 ignored the selection without a message. A map without points needs
  no point catalogue file. `pulse-ep-import-carto` keeps the threshold.
- The measurement-distance threshold is checked by one rule in
  `EPMap.calculate_areas_for_intervals`, `POST /calculate_areas_for_intervals`
  and `POST /save_report`: `None`/`null` or a nonnegative number. Booleans and
  strings are refused everywhere — the Python method read `True` as 1 mm, and
  `/save_report` accepted `"5"`. The REST bodies refuse non-finite numbers;
  the Python method still takes positive infinity as "every vertex".
- MCP: the replies of `fetch_points` and `fetch_waveform` carry
  `"anonymized": false`, because the file they point to is the stored data
  (see *Security*). `examples/python/mcp_analysis.py` reports
  `replies_anonymized` and `downloaded_file_anonymized` in place of one
  `anonymized` value.
- Requests that used to compute something now fail with 400: a negative,
  non-finite or non-numeric `distance`, an interval with `lower > upper` or a
  NaN bound (0.6.0 returned an area of 0), a `colormap_id` that does not exist
  in `POST /save_report`, a JSON body that is not an object.
- Report workbooks hold unrounded values (0.6.0 rounded to four decimals) and
  interval headers with the full bounds (`0.0–0.375 (abs)`, formerly
  `0.0–0.4 (abs)`). Sheet and file names are sanitised.
- `EPMap.repair_and_simplify_mesh` no longer replaces `act_bip` and
  `scalar_fields` with copies resampled onto the display mesh; an analysis
  after `generate_anatomical_pv_mesh()` or `extract_mesh_data()` works on the
  source field. `plot_mesh` no longer writes its outlier clipping into the
  stored field.
- The synthetic EnSite fixture is `Contact_Mapping_Model-bipolar.xml`; its
  `Polygons`, `Surface_of_origin` and `# mapping pts` headers state the counts
  the file contains.

### Fixed

- **Windows: member names of a directory export.** A directory listed its
  files with backslashes, while archives and the importers use forward
  slashes. An EnSite X export imported from a directory on Windows then
  missed its point and waveform files. Directory sources now name members
  with forward slashes on every platform.
- **Windows: store keys of EnSite X signal windows.** The key of a signal
  window, and with it the uri kept in the database, held a backslash between
  folder and file name. Keys now use forward slashes on every platform.
- A failure in the signal stage of an import no longer leaves Parquet files
  without a database row. `ingest_waveforms` removes the windows it created
  when the reader or the store raises; the command-line importers and the
  import queue remove them when the database then refuses the rows
  (`discard_stored_waveforms`). `FilesystemStore` gained `delete`, `exists`
  and `uri_for`, and writes a window under a temporary name that it moves into
  place, so a failed write leaves no truncated file.
- `pulse-ep-import-ensite --waveforms` stored every signal row without a map
  (`map_id` NULL), so a point's windows could not be selected by map and were
  listed under every map of the study, anatomy shells included. A row of a
  DxL signal file is now linked to the map whose point tables lie beside the
  file, as the import queue already did. Continuous recordings belong to the
  study and keep `map_id` NULL. Two maps of one name in a study are not
  guessed between (`study_map_ids`). Rows stored by an earlier command-line
  import keep NULL until the export is imported again.
- The error of `iter_dxl_waveforms` for a short or unreadable row, which is
  raised only when no `DxlSignalReport` is passed, states the row's sample
  count and names that argument.
- `tools/audit_native_surfaces.py` rejected the public EnSite X fixture, whose
  polygon indices are written as `3.0000`; it now accepts integral values in
  either notation. A test runs the audit on both public fixtures. Its
  independent reader takes `Map_status` 0 and 1 as valid.
- The `Map_status` codes of EnSite X are documented as the export states them
  (0 good, 1 scar, 2 unsampled).

- `interpolate_scalar_values(…, distance_threshold=None)` on a map with
  measurement positions returns the unmasked field instead of raising.
- The MCP client asked `/epmaps/get_attributes` for `map_id`; the endpoint
  takes `map_ids` and answered 400, so `map_summary` never showed attributes.
- The MCP waveform tools reported `"unit": "mV"` for every channel.
- A surface that the repair step empties, such as a single open face, is shown
  from its source triangles; `GET /get_mesh_data` failed on it.
- A report leaves the relative columns blank for a map whose maximum is not
  positive instead of evaluating reversed bounds.
- `GET /get_mesh_data` returned an empty `scalar_unit` when the field was
  requested under a legacy name (`act`, `vol`); it now returns the unit of the
  field the name resolved to.
- The source archive lacked `tools/`, the R and browser checks under `tests/`
  and `publication/mcp_evaluation/model_tasks.json`, so five tests could not
  run from it and the guides pointed at files it did not contain.
  `MANIFEST.in` lists them, and a test compares the manifest with the tree.
- `docs/reference/rest-api.md` and `examples/matlab/pe_to_openep.m` still
  described the pace-score encoding of 0.6.0 (negative scores in the
  activation slot of the OpenEP export). They describe what this release
  writes.
- `pulse-ep-migrate` adopts databases that have no `alembic_version` table
  instead of failing with "relation already exists": a database created by
  `create_all()` up to 0.5 receives the three baseline columns (`studies.vendor`,
  `studies.provenance`, `epmaps.scalar_fields`) and is stamped at the baseline
  revision; a database that `init_db()` created on a later release is stamped at
  the revision its objects match. The later revisions then apply as usual.
  `tools/upgrade_legacy_database.sql` is the same upgrade as plain SQL.
- `init_db()` (server start, `pulse-ep-create-user`) no longer lets the schema
  drift ahead of its Alembic stamp: a fresh database is created with
  `create_all()` and stamped at head; a database without a stamp is adopted as
  above; a database under Alembic gets its pending migrations applied instead of
  `create_all()`.

### Security

- Self-registration is off unless `PULSE_EP_ALLOW_SELF_REGISTRATION` is set to
  `1`, `true`, `yes` or `on`. `POST /register_user` then answers 401 without a
  token and 403 for a `user` or `readonly` token; an administrator's token
  creates accounts as before, and so does `pulse-ep-create-user`. `/register`
  redirects to `/login`, which no longer links to it. `pulse-ep-init` writes
  the setting as `0`, also into an existing `.env` that lacks it. A deployment
  that relied on open registration has to set the variable.
- A server behind gunicorn does not start without `PULSE_EP_JWT_SECRET_KEY`.
  0.6.0 signed with a fixed, published placeholder when no key was set. This
  release never signs with a published value: the key counts as missing when
  it is unset, empty or one of four example values — the two that
  `.env.example` files shipped and the two that the documentation showed
  (`change-me-in-production`, `dev-only-not-secret`). The development server
  `pulse-ep-server`, a single process, then signs with a random key that ends
  at its restart, and warns. Under gunicorn — the Docker image starts two
  workers — a random key per process would make each worker reject the
  other's tokens (measured with two workers: 35 of 60 authenticated requests
  answered 422), so the application refuses to load there and gunicorn exits
  with the reason. uWSGI and mod_wsgi are recognised by the module they embed;
  that path has not been run. `.env.example` leaves the key empty;
  `pulse-ep-init` writes a generated key and replaces an example value in a
  kept `.env`. **A deployment that ran on a placeholder or without a key must
  set one before upgrading**; all sessions end once.
- MCP replies say what was redacted. `anonymized` is true only when the reply
  and any file it points to passed the anonymiser; download replies add
  `reply_anonymized` and `file_anonymized`. `fetch_points` (point ids, tags,
  annotation times as CSV) and `fetch_waveform` (the stored Parquet file with
  its metadata) hand over stored data and now answer `"anonymized": false`
  with a note; in 0.6.0 they answered `true`, and the guide said downloads
  pass the anonymiser.
- MCP `fetch_map` replaced the study name only if the session had called
  `list_studies` before. As the first call of a session it wrote the name
  into the file, or returned it inline, under `"anonymized": true`. It now
  takes the name from the export it is about to hand over.
- The registration page no longer offers a role.

### Known limits

- **Windows.** The test suite and the end-to-end example run on a Windows
  runner of GitHub (`.github/workflows/tests.yml`). gunicorn does not run on
  Windows, so only the development server (`pulse-ep-server`) is available
  there, and the settings file written by `pulse-ep-init` does not get the
  owner-only file mode it gets on POSIX systems. The MATLAB, R and ParaView
  clients were not run on Windows for this release.
- **Pace-match scores in the legacy array.** The first column of `act_bip`
  (Python attribute, database column, raw REST export, the file written by
  the MCP tool `fetch_map`) is the exported CARTO `LAT` column. On a pace map
  it holds the scores as −100…0, unlabelled; the raw point annotations hold
  the vendor's values likewise. Typed fields and the OpenEP export do not.
  Read scores from `pacemap_score`. `docs/reference/quantities.md` lists the
  places. Moving the scores out of the column needs a migration together with
  `pulse-ep-tag-maps` and the figure generators, which read it.
- **The `LAT` quantity is inferred unless declared.** The import review
  preselects "Infer from sign (ambiguous)" and `--lat-quantity` is optional,
  so an activation map whose times all lie in [−100, 0] ms is imported as a
  pace map unless the operator intervenes. The plan is prepared without
  reading the meshes and cannot warn; `kind_basis: "inferred"` marks the
  field afterwards. Fields stored by earlier releases carry no such mark.
- **Selected maps that fail to decode.** A selected CARTO map that cannot be
  read is skipped with a message in the server log and the job still ends in
  `done`, unless a `LAT` quantity was declared for it. A study that already
  exists under the same name is not written again: the job ends in `done`
  and points at the stored study.
- **CARTO study names depend on the path.** The name is a component of the
  export's directory path joined with the name in the catalogue. Two exports
  under equally named directories with the same catalogue name are taken for
  one study. An archive is unpacked into a temporary directory for the plan
  and again for the commit; where the temporary directory itself is the path
  component that enters the name (a `TMPDIR` three levels deep), the two
  names differ and the commit imports nothing.
- **Colourless CARTO surfaces** with fewer than five points are imported
  through the import queue only, not by `pulse-ep-import-carto`. The audit of
  clinical mesh files exercised the mesh reader, not the import into a
  database.
- **MCP redaction** covers replies and the `fetch_map` file. The files of
  `fetch_points` and `fetch_waveform` are not redacted; map names, tags,
  point ids and times are not redacted anywhere.
- **Access control is per deployment.** Roles are global; every account reads
  every study. `POST /api/import-jobs` accepts any path the server process
  can read, from accounts with the `user` or `admin` role, and every account
  can list the import jobs with their server paths. There is no audit log.
  See `docs/guides/deployment-checklist.md`.
- **The signing-key check** recognises gunicorn, uWSGI and mod_wsgi. Another
  multi-process server is not recognised and would run with one key per
  process if none is configured.
- **Area endpoint input.** Malformed interval lists are answered with
  Python's own message text. A colormap with descending bounds can be
  created; a report on it shows an error per map. In relative mode the viewer
  takes minimum and maximum from the decimated, masked display mesh, while
  areas are computed on the full mesh. `scalar_name` of `GET /get_mesh_data`
  echoes a legacy name as asked; the area reply names the resolved field.
- **Clients not run in the test suite.** The MATLAB and R clients and the
  browser check under `tests/` are not called by pytest or CI.

## [0.6.0] — 2026-09-08

### Added

- An installable MATLAB toolbox and optional `pulseep.Client` session wrapper
  around the existing functions: login, study/map tables, selective raw data,
  point pages, waveform metadata/download, interval areas and OpenEP export.
  Tokens are transient; existing direct function calls remain supported.
- Raw `include=mesh,fields,points,markers,waveforms` selects response components
  on the server. Omission retains the full export; an empty selection returns
  metadata only. Unselected point, marker and waveform relations are not loaded.
- Optional OpenEP signal export (`include_signals=1`, CLI `--include-signals`,
  MATLAB `IncludeSignals`): bipolar and paired unipolar electrograms,
  reference signals and available ECG leads are aligned by recorded point and
  channel identities. Missing samples remain NaN, units and sample counts
  accompany the arrays, and mixed sampling rates require separate exports.
  Unknown amplitude units remain unknown unless an explicit calibration is
  supplied. A MATLAB signal example uses the native OpenEP accessor.
- EnSite DxL row-wise `Wave_rov`, `Wave_uni_*` and `Wave_refs*` import, with
  per-point or freeze-group links. Point tables without a DIF mesh can now
  form a point-only map. Reference ticks, relative curtains and manual
  reference adjustments are retained for sample-rate-aware annotation export.
- CARTO per-point `ContactForce.txt` import and OpenEP force courses. REST and
  CLI share waveform selection, including stored contact-force windows.
- Explicit OpenEP RF marker selection by study or placed-point database IDs.
  Available tag parameters enter `rfindex`; original attributes are retained.
  PFA sites and generic markers are excluded from RF fields. Manual RF and
  grid histories are not inferred from summary tags.
- `pe_openep_conduction_velocity` calls OpenEP with physical LAT in ms,
  accounts for reference offsets and sample rates, respects known windows of
  interest, and rejects duplicate/degenerate point locations and pace scores.

### Fixed

- CARTO contact force is matched within the selected map, including when
  older waveform records are stored at study level. Repeated point numbers
  in another map can no longer supply the wrong force recording.
- ECG windows must share the primary signal's start, rate and length. DxL
  ECG leads are matched independently; isolated second-unipolar/reference
  recordings are retained. Invalid calibration factors are rejected even
  when no signals are available.
- OpenEP standard scalar/point values now convert compatible declared units
  and omit unsupported units with notes. Standard surface columns apply the
  validity mask; named containers retain the original data and units.
- `pe_openep_ablation_area` handles OpenEP's failures for zero, one or two RF
  markers and empty coverage without changing the exported marker data.
- Source distributions now include the MATLAB/R/ParaView/Python examples,
  documentation, deployment files and synthetic reproduction fixtures.
- CARTO signal exports without a declared gain no longer label raw counts as
  mV. Waveform sample rates are normalized to Python floats for PostgreSQL.
- Malformed interior CARTO signal rows now fail explicitly so that subsequent
  samples cannot shift relative to their annotations. A truncated final row
  is omitted and reported in the waveform metadata and OpenEP notes.
- OpenEP force courses now use numeric point × sample × 2 arrays and relative
  milliseconds; the former EnSite output contained absolute epoch seconds.
- Additional scalar fields with missing/non-finite values now serialize as
  JSON null in PostgreSQL JSONB and reload as numeric NaN. Previously a NaN
  in such a field could cause the study transaction to fail.
- OpenEP `.mat` exports use cell arrays for point names/tags and column
  vectors for numeric measurements, so native OpenEP counts points rather
  than characters and receives the expected array shapes. Connectivity is
  written as double precision for MATLAB's `triangulation` constructor.
- The MATLAB REST client normalizes mixed empty/nonempty per-point tag lists
  to the same nested cell representation as MAT-file exports.
- CARTO LAT fields outside [-100, 0] now retain activation-time semantics
  even when entirely negative. The previous sign-only heuristic could produce
  alleged pace scores above 100%. Both signs of the missing-data sentinel
  are excluded. This applies to newly imported maps; existing stored studies
  are not relabelled automatically.

### Changed

- OpenEP exports retain all named vertex fields in `surface.signalMaps`
  and point measurements in `electric.signalProps`, including additional
  quantities and multiple fields of the same kind. Units, kinds, missing
  values, and surface provenance/validity masks accompany the values.
  Original positive pace scores remain accessible alongside the negative
  compatibility encoding. Stored surface normals and the study vendor are
  also exported. The MATLAB REST client normalizes the additional containers.
- OpenEP pace-map export now follows CARTO's negative-score convention:
  `surface.act_bip(:,1)` and the point annotation difference carry
  `-abs(pacemap_score)`. Missing scores remain NaN; real activation-time
  fields retain their values. `userdata.pulse_ep` identifies the quantity,
  units and encoding, while notes describe any reconstructed reference origin.
  Original database values and raw REST annotations are unchanged.
- The MATLAB OpenEP demo now executes OpenEP surface-area, mean-voltage and
  low-voltage-area analyses and verifies the areas independently. It displays
  pace maps with a correctly labelled score colour bar. Documentation describes
  the required data, display mask, toolbox dependencies and analysis limits.

## [0.5.0] — 2026-09-07

An imported map can be handed to [OpenEP](https://openep.io) as its own
`userdata` structure. This provides database-backed access for maps from
CARTO and EnSite X to OpenEP analyses supported by the exported quantities.

### Added

- **`GET /epmaps/<id>/openep`** serves the structure, and
  `examples/matlab/pe_to_openep.m` reads it. MATLAB is a client of this API
  like the viewer and the other example scripts — no database credential, no
  file handed over out of band. **`pulse-ep-export-openep`** writes the same
  structure to a `.mat` for a bulk export on the machine holding the database.
  Both go through one mapping, in Python, where tests pin it: no CI runs
  MATLAB, so the part that decides anything should not live there. What is left
  for MATLAB is what JSON and `.mat` cannot express — matrices arrive as nested
  arrays, and `surface.triRep` has to become a `triangulation` object.
- Geometry, the rim flags, the five surface quantities OpenEP has slots for,
  and the measurement points with their positions, tags, voltages, electrode
  names and annotation components. Those last line up without interpretation:
  both sides record where a beat sits in the window recorded for it.

- **Contact force per point.** OpenEP wants a value at the annotation and the
  course around it; CARTO writes exactly that, one file per acquired point,
  while EnSite X writes per *segment*. The bridge is the clock, so two absolute
  times that were being dropped are kept now: `refTime (abs)` becomes a point's
  `annotations["start_time"]`, and `t_secs`/`t_usecs` become a window's
  `meta["start_time"]`. The export then finds the window covering each point.
  A point no window covers is NaN and counted in the notes, and where the
  course is a slice of a segment window rather than a per-point recording, the
  notes say that too.

### Notes on what it cannot do

- In 0.5.0, the surface activation-time column is left NaN for pace maps.
  Version 0.6.0 replaces this with negative-score encoding.
- Electrograms and ablation data are left out. The first would dwarf
  everything else, which is why importing them is opt-in too; the second would
  mean deciding which of a study's VisiTag sites belong to which map, and the
  exports do not say.
- Format knowledge is from `importcarto_mem.m` in openep-core (Apache-2.0).
  No code is taken from it, and none from openep-py, which is GPL-3.0 and so
  cannot be reused here.

## [0.4.5] — 2026-09-07

The files an EnSite X export has always carried and pulse-ep never read. Five
families of per-timepoint data are imported now, and with them the question
they answer: **how densely was this chamber actually sampled** — and therefore
where a map rests on measurement and where on interpolation.

### Added

- **Contact force, electrode locations, contact index and the four magnetic
  location variants.** They are one family — a preamble, legend blocks, a
  `t_dws` header and a sample matrix — so one reader serves all seven files,
  and they go into the Parquet store the signals already use: same shape,
  same study clock, same reason to live outside the database. Opt-in with the
  waveforms, since that is what they are.
- **The model point cloud.** Every position the mapping catheter's electrodes
  reported while the anatomy was collected — 198 186 of them on a real export,
  over two hours ten. It is the one export spanning the whole study rather than
  a segment, and the only one that can say how well a chamber was covered: on
  that export half the mapping mesh's vertices have a collected point within
  1.9 mm and none is further than 10 mm from one. Both coordinate frames are
  kept, so the registration between them is recoverable from the pairs; it is
  recorded nowhere else. 14.7 MB of CSV becomes 4.2 MB of Parquet.
- **A unit for every stored channel** (`waveforms.units`, migration
  `a1c3e5f70b92`, additive). Per channel and not per waveform because one
  vendor file mixes them: a contact-force export carries grams, degrees,
  millimetres and degrees Celsius side by side. A projection takes its own
  channels' units, and a file written before this reads back as `unknown`.
- **`waveforms.size_bytes` is filled** — what a client is about to download.
  Only the store can say it, since Parquet compresses; it is set on both paths
  that write a row.

### Changed

- **A map is named what the operator called it.** Every EnSite X DIF mesh is
  called `Contact_Mapping_Model`, so the file stem named the file and not the
  map; the DxL point exports carry `Map name:`, which is what stood on the
  system's screen. The stem moves to `attributes["source_stem"]`, and the
  plan's name wins at commit so a reviewer's correction sticks. **Existing
  studies keep the names they were imported under**; this changes what a new
  import stores.
- **The import review lists the anatomy volumes**, not a file count. An import
  reading "2 files" held ten volumes — a left atrium, an endocardium, six
  wall-thickness shells, the channels and the fat infiltration. The names are
  read by streaming the DIF, so the 31 MB of vertex text is skipped: naming
  nine volumes costs a fourteenth of decoding them.
- **VisiTag ablation sites are no longer flagged as unverified.** A co-author
  confirmed the parser against a real export, so the warning the import plan
  showed every reviewer — telling them to check the sites before relying on
  them — is gone. The docstring records what was verified and what the
  fixtures do and do not stand for.

### Fixed

- **A unipolar DxL channel overwrote its bipolar namesake.** Only `PP` carries
  polarity in its *kind*; `CFEmean_bi` and `CFEmean_uni` both resolved to
  `cfe_mean`, and since a map's channels merge by point id the file parsed last
  won and the other measurement vanished without a word. Polarity is also
  decoded in one place again — `_dxl_quantity` had grown a second decoder
  beside `split_polarity`, the arrangement that once let grouping and the
  descriptor disagree about a filename.
- **EnSite X signals are not millivolts, and no longer claim to be.** The
  parser applies no gain and the export declares neither a unit nor a scale
  anywhere in its preamble. Those channels read `unknown`. CARTO's do apply a
  gain, so theirs say `mV` — a fact rather than a convention now.
- **The trailing `EOF` marker is not a sample.** Every one of these exports
  ends with one, and the CSV reader turns it into a row carrying a timestamp
  and nothing else. Dropped centrally rather than in each reader.

- Geometry-only EnSite X anatomy meshes now render in the web viewer without
  requiring or inventing scalar values. The viewer uses a neutral surface
  colour and preserves the map name. Raw geometry export is unchanged.
- Interval-area requests for maps without scalar fields, or for unavailable
  fields, return a descriptive client error instead of an internal server error.
- Removed obsolete dashboard sidebar initialization that referenced elements
  from an earlier layout; the current template already handles its resizer.

### Documentation

- Standardized all author affiliations in the software citation metadata.

### Validation

- 507 tests pass. Real CARTO and EnSite X imports were checked against
  PostgreSQL, covering 23 maps, 5,240 measurement points and signal downloads;
  all 23 pass raw and display API checks, and a real Chrome session verifies
  anatomy rendering without JavaScript errors. The per-timepoint exports were
  imported end to end from a real 6.0.0 EnSite X archive — sixteen windows,
  their units read back out of Parquet, and migration a1c3e5f70b92 applied,
  reverted and re-applied against PostgreSQL 16.

## [0.4.3] — 2026-09-07

What a fresh installation found. The 0.4.2 audit read the documentation
against the implementation; this one installed the package into an empty
directory and ran what the documentation says to run.

### Fixed

- **Mirroring to GitHub could rewind the public branch.** The job pushed its
  own pipeline's `HEAD` with `--force`, and jobs are not ordered: with a
  single runner an older pipeline can reach the deploy stage after a newer one
  has already mirrored. On 2026-09-07 pipeline #510 undid #512 that way, and
  two commits were missing from the public repository until the next push. It
  pushes the current tip of `main` now, without `--force`, so a stale push is
  refused rather than destroying history — at the price that a commit made
  directly on GitHub blocks mirroring until someone resets that branch.

- The Docker image applies versioned migrations before starting its workers.
  Creating tables first had caused the documented first-time migration to
  fail with duplicate-table errors.
- Migration configuration preserves percent-encoded database passwords.
- The shipped Jupyter notebook uses its documented static rendering backend
  and labels histograms with the retrieved quantity instead of a fixed `act`.
- CARTO import plans now respect a completely deselected map list,
  study-specific selections when map names repeat, exact map names and the
  option to omit acquisition points. Previously an empty selection imported
  every map, and a selected name could also include a deselected map in
  another study.
- The MATLAB interval-area client now preserves the nested request shape
  for a single interval as well as multiple intervals. Empty bins return
  zero; the R and MATLAB client comments now state this correctly.
- The data-model reference identifies stored triangle areas as mm² and
  distinguishes them from analysis results in cm².
- The CARTO import guide now describes CARTO; it had contained the EnSite X
  guide. It documents catalogue-only preparation, quantity inference and the
  whole-database scope of `--clear`.
- The README distinguishes direct CLI imports from reviewed import plans.
  The example login command correctly escapes special characters in credentials.
- Release instructions use a new version as an example instead of the
  already existing v0.4.2 tag.

## [0.4.2] — 2026-09-07

A release audit: the README, the guides, the example instructions and the
manuscript were read against the implementation, and what did not match was
corrected in whichever of the two was wrong. Most of it was documentation, but
not all.

### Security

- **`pulse-ep-check-mesh` carried a hard-coded username and password** and
  printed the access token it received. The account was a real one, the file
  has been in the repository since the initial commit, and CI mirrors `main`
  to a public GitHub repository — so the credential is published and removing
  it here does not unpublish it. **Anyone who used that password anywhere must
  change it.** The command now takes `--username` or `PULSE_EP_USERNAME`, reads
  the password from `PULSE_EP_PASSWORD` or a prompt, and never prints the
  token.
- **A ZIP member could write outside the directory it was unpacked into.**
  `ZipSource.materialize` joined the archive's own member names onto the
  destination, so `../`, an absolute path, a Windows drive letter or a symlink
  already present in an explicitly supplied destination would place the file
  elsewhere. Every member is now checked before any of them is written, so a
  hostile archive aborts the extraction rather than leaving half of it behind.
- **Malformed login and registration requests reached the database layer.**
  A non-object body, or a username that was not a string, produced a 500 where
  it should produce a 400; a duplicate username produced one too. The role
  escalation guard is unchanged — an unauthenticated caller still cannot ask
  for a privileged role.

### Fixed

- **A shared triangle edge counted twice in geodesic comparison.**
  `coo_matrix` sums duplicate entries, and an interior edge is contributed by
  both of its triangles — so it entered the graph at twice its length while a
  boundary edge kept its own. Every geodesic distance across a mesh interior
  was inflated, and with it the distance-based masking that decides which
  vertices are compared at all.
- **A 7-Zip member's name was joined onto the extraction root unchecked.**
  py7zr drops the anchor when it extracts, and CARTO archives do carry
  absolute entries, so `root / "/var/tmp/export/Study.xml"` resolved to
  `/var/tmp/export/Study.xml` — Python's `/` discards the left side against an
  absolute right side. The reader was opening the *original* file rather than
  the extracted copy, and would have failed once the original was gone.
- **`pulse-ep-init` returned generated settings without writing them.** When
  an existing `.env` was kept, a freshly generated JWT secret existed only in
  that process — the server started afterwards had none. Absent keys are
  written now, standard dotenv quoting is read and preserved, and the file is
  tightened to mode 600 whether or not this run added to it. It also says so
  when the file or the environment overrides an explicitly requested `--mcp`,
  instead of dropping the request silently.
- **Replacing an EnSite X study left its dependent rows behind.** Waveform and
  legacy point rows were not deleted with the study, so a re-import
  accumulated them. `pulse-ep-import-carto --clear` now drops every table the
  ORM declares rather than a hand-maintained list that had fallen behind.
- **Importing EnSite X signals without a store failed after writing.**
  `--waveforms` now requires `--store-dir` before anything is read.
- The demo registers its synthetic score as a `pacemap_score` field in percent,
  so it carries the same self-description an imported map does.
- The generated MCP client configuration sets `PULSE_EP_MCP_ENABLED=1`, which
  the client needs since 0.4.0 and did not receive. An unrecognised value
  disables access without preventing the server from starting.
- Account creation honours the configured bcrypt work factor on all three
  paths that hash a password.
- The Docker image installs the reporting and 7-Zip extras it was documented
  as having, renders without a display, and mounts writable, persistent
  directories for reports, waveforms and the drop directory.
- **GitHub mirroring pushed `HEAD` as `main` from tag pipelines**, so tagging
  an older commit would have rewound the public branch, and it force-pushed
  tags, which can overwrite a published release. Neither happens now.
- Installation, the demo, command options, roles, API responses, signal
  handling, viewer behaviour and the client examples were reconciled with the
  implementation; obsolete SQLite claims and instructions for clients that do
  not exist were removed.

### Changed

- The citation author order is Sven Willert, Derk Frank, Evgeny Lian.
- `pulse-ep-demo` stores its triangle areas in mm², the unit every importer
  writes and `/get_mesh_data` declares.
- One definition of what "on" means (`config.TRUE_VALUES`), shared by
  `Settings`, `pulse-ep-mcp` and `pulse-ep-init`, so the three cannot drift
  apart on a switch whose failure direction decides whether study data reaches
  a language model.
- English throughout the reader-facing material: the verification script's
  output, the synthetic-fixture and publication notes. The vendor is written
  **EnSite X**, as Abbott writes it.
- Generated documentation and local waveform stores are ignored.

## [0.4.1] — 2026-09-07

### Fixed

- **The project pointed at an address most readers cannot reach.** Homepage,
  Repository, Issues and Documentation in the package metadata,
  `repository-code` in `CITATION.cff`, and the clone commands and file links
  throughout the README and `docs/` all named the self-hosted GitLab. The
  GitHub mirror is the open-access repository — it is what the SoftwareX
  submission and the Zenodo DOI workflow refer to, and what someone installing
  the package from the public repository actually has. They resolve there now.
  `docs/release-process.md` keeps its GitLab names, because there GitLab
  genuinely is the origin that mirrors to GitHub; so does `mkdocs.yml`, which
  still publishes to GitLab Pages.
- The README's documentation paragraph linked the GitHub tree of `docs/` and
  then `docs/` again as "its sources" — the same place twice.

### Changed

- `CITATION.cff`: author order, and the `preferred-citation` block is gone
  until the SoftwareX article has a bibliographic record — cite the software
  release in the meantime.
- The Python MCP example says that MCP access is off by default and what to
  establish before enabling it.

## [0.4.0] — 2026-09-07

### Changed

- **MCP access is opt-in.** `PULSE_EP_MCP_ENABLED` no longer defaults to on: a
  deployment serves an AI client only where it is set to `1` — at the server
  and in the MCP process both — and anything unrecognised, an empty value or a
  typo, leaves it off. 0.3 had it the other way round, failing open on the
  argument that the switch grants no access of its own. That is the wrong
  direction for this particular switch: what it governs is study data leaving
  the deployment for a language model, and a deployment that has never
  considered the question should not already be answering it.

    **Upgrading:** a 0.3 deployment that serves MCP without having set the
    variable stops serving it. Set `PULSE_EP_MCP_ENABLED=1` at both ends to
    restore access — after the check described below. Nothing else changes and
    no migration is involved; every other client is untouched.

- **What has to be established before enabling it is now written down**, in the
  MCP guide, the CLI reference, `.env.example`, and at the prompt
  `pulse-ep-init` asks the question at. Serving MCP sends study data to a
  language model — in most setups a third-party service, outside the systems
  the data was approved for — and whether that is permitted depends on rules
  this software cannot check: institutional policy on research and patient
  data, the terms and any ethics approval the studies were collected under, the
  agreement with the AI provider. Where those require more than the anonymiser
  provides — it replaces study names, paths and free-text fields, and sends map
  names, quantities and measured values unchanged — the software must be
  adapted to meet them **before** it is switched on. Anonymisation is a
  safeguard against accidental disclosure, not a certificate that what leaves
  is anonymous in the sense a particular rule means it.

### Fixed

- Messages and documentation that still described the switch as opt-out: the
  `--enabled` flag advertised itself as the default; `pulse-ep-mcp` told an
  operator to *remove* the setting in order to allow access, which now denies
  it; the error raised against a refusing server named `PULSE_EP_MCP_ENABLED=0`
  as the cause when the variable is simply unset; the CLI reference listed no
  `--enabled` row at all; and the MCP guide's configuration table never
  mentioned the variable that governs all of it.

## [0.3.1] — 2026-09-07

A documentation release. 0.3.0 changed what the project *is* — a fourth
surface, a role the server enforces, a one-command setup — and the two files
a reader meets first still described the one before it.

### Fixed

- **`README.md` and `ARCHITECTURE.md` described the 0.2 project.** Both listed
  three surfaces where there are now four, a console-script list without
  `pulse-ep-init` and `pulse-ep-mcp`, and a top-level `alembic/` directory that
  stopped existing when the migrations moved into the package — so the
  documented way to create the schema pointed at a path an installed
  deployment does not have. The quickstart still walked through the six manual
  steps `pulse-ep-init` now does in one, the extras list omitted `[mcp]`, and
  neither file mentioned that signal traces are imported at all, let alone that
  they are opt-in because they dwarf the rest of an export.
- `ARCHITECTURE.md` claimed `conftest.py` and the synthetic demo are the only
  places that generate test input; a test needing a particular shape — a folded
  surface, a mesh with a reordered colour section — builds one inline. It also
  now writes down two design decisions that existed only in the code: roles are
  enforced rather than annotated, and what leaves a deployment towards an AI
  client is the operator's decision, not a tool's.
- A stray changelog line, appended below the 0.1.0 notes when the 0.3.0 entry
  was assembled, duplicated the half-open surface-area bins already described
  under 0.3.0.

## [0.3.0] — 2026-09-07

### Security

- **`/register_user` had no authentication and took the role from the request
  body**, so anyone who could reach a deployment could ask for `role: admin`
  and get it. The REST reference has always described the endpoint as admin
  only. Registration stays open — the bundled UI has a page for it — but an
  unauthenticated caller may now only ever create a plain `user`; naming a
  privileged role requires an administrator's token.
- **The `role` claim was minted at login and never read again.** The four
  endpoints documented as admin-only were open to every account, and the
  read-only user the MCP guide recommends could set map attributes and delete
  colormaps and reports. Three roles are enforced now — `admin`, `user`, and
  `readonly`, refused on every endpoint that changes stored state, which is
  what makes a read-only MCP account a property of the deployment rather than
  a sentence in a document. Reads that arrive as `POST` (a filter, an area
  integration, a comparison) stay open. An account whose role claim predates
  this is treated as an ordinary user: nobody is locked out, nobody promoted.

### Added

- **`pulse-ep-init`** brings a fresh installation to a running state in one
  command: it writes `.env` with a generated JWT secret, creates the waveform
  and drop directories, applies the migrations, seeds the colormaps, creates
  an administrator and, on request, a `readonly` account for the MCP server —
  printing the client configuration to paste. The quickstart was fifteen
  commands, and the ones easiest to miss are the ones whose absence looks like
  a different bug. Interactive where there is a terminal, flags and defaults
  otherwise, and idempotent: an existing `.env` is kept, migrations run only
  when behind, and an account that exists is left alone with its password
  unchanged — never reported as though a new one had been set.
- **MCP access can be switched off** (`PULSE_EP_MCP_ENABLED=0`), at both ends
  with one setting: the server refuses requests that identify themselves as
  MCP (`403`, other clients untouched), and `pulse-ep-mcp` refuses to start.
  Until now that decision lived only with whoever started the MCP server; a
  deployment had no say. The MCP identifies itself on every request
  (`X-Pulse-EP-Client`), which also makes AI access visible in the server log —
  a gate against a forgotten or misconfigured MCP, not against a person with
  valid credentials, for whom the boundary is the account.
- **An MCP server** (`pulse-ep-mcp`, extra `[mcp]` of a source installation): read-only
  access to a deployment for an AI client, as a fourth peer beside the REST
  API, the viewer and the toolkit — and a client of the same JWT endpoints,
  not a second route into the database. It answers what SQL on the database
  cannot: signal samples (which live outside it as Parquet), what a map's
  scalar fields mean and range over, and the operations that are computation
  rather than query. The complete stored data is reachable too — `fetch_map`,
  `fetch_points` and `fetch_waveform` write it next to the client and return
  the path, because one real map is 3.2 MB of JSON: in a file it can be
  computed with, in a context window it only fills it.
- **Study identity is anonymised by default** in MCP results. A study is named
  after its export, and a real one has the shape of this invented example —
  `10054321_XY_AB 01_02_2020 09-15-00` — a case number, initials and the time of the procedure — which is
  also embedded in stored file paths. The alias is the database id
  (`study/12`): no key file, no mapping table. Map names, quantities, units and
  signal values are untouched. `--no-anonymize` (or
  `PULSE_EP_MCP_ANONYMIZE=0`) switches it off for local work; no *tool* can,
  because a model must not be able to lift the restriction it is under. See
  [the MCP guide](guides/mcp.md).
- **`GET /epmaps/<id>/points`** and **`GET /epmaps/<id>/waveforms`** serve a
  map's points and its signal windows on their own. Both were only reachable
  through `/get_mesh_data?representation=raw`, which returns a whole mesh
  alongside — tens of thousands of vertices to read a few hundred
  measurements.
- **`waveform_from_parquet()`** reads a downloaded waveform back without a
  store around it — what every client of `/waveforms/<id>/download` otherwise
  has to reimplement.
- **A CARTO pace map's points carry their pace-match score.** CARTO writes the
  score per point exactly as it writes it per vertex — as the annotation
  difference `Map_Annotation - Reference_Annotation`, negative, with `-10000`
  on the reference beat that is never scored against itself — and the
  conversion labelled that difference `activation_time` on every map. So a
  pace map's points carried "activation times" of -50 … -100 ms, one of
  -10000, and the only per-site measurement of a pace map was invisible
  under that name; a client sampling the vertex field at the point instead
  got the vendor's interpolation, which differs from the point's own score
  by more than two points at 21 % of the points of a reference study.
  Points now follow the mesh's verdict (`point_primary_kind`): on a pace map
  the difference is `pacemap_score` (%), sentinels and non-percentages are
  omitted, on an activation map it stays `activation_time`. Verified against
  the `_car.txt` of 59 pace maps: 2987 of 3021 points identical, the rest
  correctly missing. An export that writes the scores unsigned is still
  classified an activation map — the `pacemap` attribute remains the override.
  The mesh's verdict is read from the **column** the points correspond to: a
  scalar field records which CARTO column it came from (`carto:LAT`,
  `carto:Paso`), so an activation map whose export also fills `Paso` — now
  possible, since colour columns are read by name — keeps activation times on
  its points instead of having them read as percentages.
- **Measurement points carry their annotation components**
  (`MeasurementPoint.annotations`, `measurement_points.annotations`, migration
  `f3a8b5c6d201`): the window's first sample on the study clock, the reference
  and mapping annotations as offsets into it, and the window of interest —
  what says where in a 2.5 s signal window a point's beat sits. Only the
  *derived* value (the activation time or pace-match score) had survived into
  the vendor-neutral point; the components lived on in CARTO's fixed-column
  `ep_map_points`, which only `pulse-ep-import-carto` writes, so a study
  imported through the drop directory had them nowhere. A stored waveform
  records the same facts under the same names, so a point and its window now
  agree by construction rather than by coincidence.
- **`pulse-ep-import-carto` built its measurement-point rows by hand**, so
  every field added to the point since — `tags`, and now `annotations` —
  reached the database on the queue path and was silently null on the CLI one.
  Both paths go through `measurement_points_to_models` now and produce
  identical rows.
- **Measurement points carry their tags** (`MeasurementPoint.tags`,
  `measurement_points.tags`, migration `d7e2c4a9f1b6`): the names of the
  markers the study catalogue put on the point — `Location Only` on the
  reference beat of a pace map, `Scar`, `His`, a study's own labels —
  resolved through the study's `TagsTable`. The catalogue's element text had
  been discarded by a stub (`xml_proc.str2var` returned `None` for every
  non-empty string), which is why `<Tags>` looked empty in every parsed
  study.

- **CARTO signals are imported.** Every acquired point has a
  `*_ECG_Export_*.txt` — 2.5 s of all 78 channels at 1 kHz — and none of them
  were ever read; the note in the code said "too large for DB storage", which
  was true of the relational database and not of the Parquet waveform store
  that has existed since. Opt-in (`pulse-ep-import-carto --waveforms
  --store-dir …`, or the waveform selection in the import plan), converted to
  millivolts, timestamped on the study clock, and stored with the points taken
  from that window and the channels each of them was annotated on. A
  multi-electrode catheter acquires many points from one recording — in the
  reference export 1934 points share 699 windows — so the samples are stored
  once and every point references that copy. About 20× smaller as Parquet than
  as the exported text.
- **`interpolate_scalar_values(method=…)`** — the method only ever masked the
  vendor's own per-vertex field. It can now compute the field from the map's
  measurement points instead: `gaussian` (straight-line distance) or
  `geodesic` (along the surface, via the heat kernel — two sparse solves, not
  one distance field per point). `cycle_length` interpolates activation times
  cyclically, so late meets early instead of averaging straight through a
  reentrant wavefront. The default stays `mask`; see
  [Masking and interpolation](guides/interpolation.md).
- **`pulse-ep-migrate`**, and the migrations now ship inside the package.
  `alembic upgrade head` only ever worked from a source checkout — an
  installed deployment had no way to run them, which the promise that
  existing databases keep working across releases depends on.

### Fixed

- **A histogram's top bin dropped its maximum.** Adjacent bins stopped
  counting a boundary value twice — `area_of_range` is half-open, as the REST
  reference always said — and every caller moved to the new rule except
  `plot_histogram`, whose highest bin then lost every vertex sitting exactly
  at the top of the range. On a three-value sample the bins summed to two
  thirds of the surface, and the third that vanished was the perfect pace
  match.
- **Re-seeding a colormap corrected only one of its display flags.**
  `pulse-ep-populate-colormaps` learned to bring `is_relative` in step with a
  changed definition but left `clipping` and `use_gradient` at whatever the
  database was first seeded with — so `viridis_0_3_mV`, whose fixed 0–3 mV
  scale depends on clipping being on, would have kept the wrong setting on any
  database seeded before it existed. All three are synced now; colours and
  intervals still stay as the operator edited them. A definition carrying
  annotations but no intervals now reports which colormap is wrong instead of
  failing inside `len(None)`.
- **The CARTO mesh reader took its per-vertex columns by position.** A `.mesh`
  file names its own columns, and only three of them were read: `Paso` (the
  pace-match score), `µBi` and the entire `[VerticesAttributesSection]`
  (`SCAR`, `EML`) never arrived, and an export ordering the columns
  differently would have had every quantity mislabelled without a word.
  Columns are now taken by name, unknown ones import under their raw CARTO
  token, and empty ones — most of the thirteen, in any given export — are not
  registered at all.
- **The cross-language examples worked for CARTO only.** ParaView, R, MATLAB
  and the Jupyter notebook all defaulted to `scalar_name = "act"` — a
  CARTO-only name that every EnSiteX map rejects, so the ParaView exporter
  failed with `Unsupported scalar_name: act` on exactly the vendor 0.2.0 was
  released for. They now omit the name and take the map's own primary
  quantity.

### Added

- `/get_mesh_data` echoes the `scalar_name` it used, so a client that omits
  the parameter can tell what it received.

## [0.2.1] — 2026-09-06

Everything here was found by installing 0.2.0 from its published tag into a
clean directory and walking through the documented setup against real
exports. None of it was visible in a working copy, and none of it was caught
by the test suite — the gap was that nothing exercised the *installed*
package or the viewer end to end.

### Fixed

- **EnSiteX maps could not be displayed in the viewer at all.** The mesh
  endpoint projected measurement positions from the legacy CARTO `xyz`
  array, which EnSiteX imports never populate, so every EnSiteX map failed
  with `self.xyz must be defined`. Positions now fall back to the
  vendor-neutral measurement points, and a map with no measurements at all —
  a DIF mesh carrying only per-vertex fields — renders unmasked instead of
  failing.
- **A reload stacked meshes instead of replacing them.** The scene was
  cleared only on a first load, so changing the datatype, colormap or
  distance added another mesh on top of the previous one. Clearing now also
  keeps the scene's lights (it used to remove them) and disposes geometries
  and materials, which a 50k-vertex mesh reloaded on every change otherwise
  leaks.
- The viewer sent the literal string `"null"` as `scalar_name` when no
  quantity had been chosen yet; the parameter is now omitted so the server
  resolves the map's primary quantity.
- The datatype selector was populated by a function that was never called,
  leaving it empty after the hardcoded ACT / VOL options were removed.
- **`pulse-ep-import-carto` produced studies the rest of the platform could
  not recognise.** The CLI has its own import loop, and it never set
  `vendor`, never wrote vendor-neutral `measurement_points` (only the legacy
  fixed-column rows), and reported every per-point XML as a failed study —
  ~1946 warnings on a real export, and never wrote `scalar_fields` either —
  so a CARTO map reached the viewer with no quantities to offer at all. A
  CARTO study imported the documented way therefore could not be compared
  with an EnSiteX one, which is the point of 0.2.0.
- Study names began with the literal `"None-"` when an export sat in a path
  too shallow for the distinguishing component; the name now falls back to
  the study's own name.
- **Three console scripts were broken once installed.**
  `pulse-ep-populate-colormaps` pointed at a `main` that did not exist;
  `pulse-ep-extract-meshes` ran its whole body at import time, so it
  demanded a database connection merely to be imported, and had no `main`
  either; `pulse-ep-tag-maps` parsed `sys.argv` at import, which made
  argparse read *the importing program's* arguments and call `sys.exit(2)`.
  A test now checks every declared entry point.
- **A fresh install failed on Python 3.13 and 3.14.** Five dependencies were
  capped below their current major (`pyarrow<21`, `pillow<12`, `lxml<6`,
  `trimesh<5`, `pandas<3`), and newer Pythons only get wheels for recent
  releases — so pip fell back to building pyarrow from source and failed,
  while `requires-python` still advertised `>=3.10` with no upper bound. The
  caps now admit the current major of each dependency.

### Changed

- The CI matrix covers Python 3.10 through 3.14 (was 3.10–3.12), so the
  supported range is actually tested.

## [0.2.0] — 2026-09-06

First multivendor release: CARTO 3 and EnSiteX are peers, storing values
under one vendor-neutral vocabulary so a single query spans both.

### Added

- **EnSiteX (Abbott / St. Jude) import.** `SJM_DIF_5.0` mesh decode,
  per-vertex scalar fields, measurement points from every DxL channel,
  placed points (AutoMark / PFA / lesions / labels), chamber and CT
  anatomy (`Model_Groups.xml`, `difNNN.xml`), opt-in Parquet waveform
  storage, and the `pulse-ep-import-ensite` console script.
- **A reviewable import pipeline.** `ImportSource` (directory or ZIP),
  a vendor-importer registry with auto-detection, and a
  `prepare → review → commit` plan that proposes what would be imported —
  with issues flagged — before anything is written.
- **An import queue.** `ImportJobModel` state machine, a drop-directory
  watcher that waits for a bundle to fall quiescent, the
  `/api/import-jobs` REST layer and a browser review UI.
- **Map comparison.** `POST /api/compare` computes a delta field between
  two maps, with euclidean or geodesic correspondence; the latter uses a
  Heat Method solver (Crane et al. 2013).
- **A two-layer vocabulary.** An inventory of physical quantities
  (`KIND_SPECS`) plus a per-vendor lexicon of the tokens each system
  exports them under. Unrecognised quantities are imported under their
  raw vendor token rather than dropped.
- `GET /epmaps/<id>/scalars` — the quantities a map actually carries, so
  clients no longer have to assume field names.
- Alembic migrations, and the `PULSE_EP_DROP_DIR` /
  `PULSE_EP_WAVEFORM_STORE_DIR` settings.
- **7-Zip import support.** CARTO exports are frequently 7-Zip archives
  named `.zip`; the container is detected by content signature, so such an
  export imports without renaming. Needs the optional `pulse-ep[sevenzip]`
  extra.
- **VisiTag ablation sites** are read into study-level placed points, with
  RF parameters (duration, force, FTI, impedance drop, RF/ablation index).
  **The parser is unverified** — no real VisiTag export was available to
  test against — so it matches columns by name rather than position and
  yields no points at all when the columns are unrecognisable. The import
  plan flags any VisiTag file with that warning.
- `docs/` — a full mkdocs-material documentation site, deployed via
  GitLab Pages.
- `ARCHITECTURE.md` — internal engineering documentation (module
  layout, design decisions, quality gate).
- Cross-language [examples](examples/index.md) for ParaView, R, MATLAB
  and Jupyter — each computing the per-vertex scalar histogram and the
  per-interval surface-area breakdown from the same REST payload.

### Changed

- **Scalar fields are named by the quantity they hold.** CARTO's `act`
  and `vol` became `activation_time` / `pacemap_score` and
  `voltage_bipolar`, matching EnSiteX, so one query spans both vendors.
  The old names still resolve for studies imported earlier.
- Analysis defaults resolve to a map's own primary quantity instead of
  the literal `"act"`, which only ever existed on CARTO maps.
- The viewer's data-type selector is populated from the map's real
  fields instead of a fixed ACT / VOL pair.
- CARTO gained `prepare`/`commit`, vendor-neutral measurement points, and
  no longer fails when no map filter is supplied.
- `examples/` is now positioned as the cross-language reproducibility
  statement of the accompanying software paper.

### Fixed

- `CartoImporter.parse` raised unconditionally when no map filter was
  given, so every registry- and queue-driven CARTO import failed.
- The import queue crashed on CARTO bundles, because it called
  `prepare`/`commit` — which only EnSiteX implements — without a fallback.
- EnSiteX bi/uni map pairs were split by a case difference in the filename
  and by an export typo (`-bpolar`), planning four map runs as six.
- `difNNN.xml`, the largest file in an EnSiteX export, was ignored: it
  holds the CT segmentation (endocardium, wall-thickness shells, channels,
  fat infiltration).
- Seven of eight EnSiteX DxL channels were dropped; all are read now.
- EnSiteX `adjTime` was recorded as `activation_time` although it is the
  annotation window offset, often constant across an entire export.
  Activation time now comes from the `LAT` channel.
- CARTO `prepare` reported every per-point XML in an export as a failed
  study catalogue, producing ~2000 spurious issues on a real export.
- The `ruff` version was specified three different ways, so CI
  format-checked with a different formatter than contributors ran.
- The data-model reference documented a schema that no longer existed.

### Removed

- `STRATEGY.md` — replaced by `ARCHITECTURE.md`. The cross-package
  strategy narrative is no longer part of this repository.
- `bootstrap-git.sh` — single-use Initial-commit helper, no longer
  needed.

## [0.1.0] — 2026-05-17

Initial open-source release. Extracted from the upstream
`pulse-ultimate` research codebase.

### Added

- `pulse_ep.core` — domain classes (`EPMap`, `Study`), CARTO 3 XML / mesh
  parsing, SQLAlchemy ORM models, importer, mesh processing, geodesic
  distances, surface-area integration.
- `pulse_ep.server` — Flask REST API + Three.js / WebGL 3D viewer.
- `pulse_ep.cli` — eight console scripts: `pulse-ep-server`,
  `pulse-ep-demo`, `pulse-ep-import-carto`, `pulse-ep-tag-maps`,
  `pulse-ep-populate-colormaps`, `pulse-ep-create-user`,
  `pulse-ep-check-mesh`, `pulse-ep-extract-meshes`.
- `pulse_ep.figures` — clinical heatmap generators (PDF / Excel / KML).
- `pulse_ep.examples.demo_synthetic` — self-contained synthetic
  end-to-end walkthrough, no PostgreSQL required.
- `pulse_ep.core.config.Settings` — typed configuration via
  `pydantic-settings`. Resolution order: env → `.env` → legacy
  `config.ini` → defaults.
- `compose.yaml` + `Dockerfile` — three-profile Docker stack
  (`default` = postgres only, `server` = + REST API, `admin` = + pgAdmin).
- GitLab CI matrix on Python 3.10 / 3.11 / 3.12, with `ruff` lint and
  `pytest` runs.
- Pre-commit configuration (`ruff`).
- `CITATION.cff` and MIT `LICENSE`.

### Notes

- Database schema is compatible with existing pulse-ultimate
  deployments — pulse-ep can read those databases without migration.
- Patient-identifiable data is **never** committed; all tests and
  demos run on synthetic meshes generated by
  `pulse_ep.examples.demo_synthetic`.
