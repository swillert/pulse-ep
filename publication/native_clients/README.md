# Native MATLAB, R and OpenEP runs

These runs exercise the MATLAB and R clients and OpenEP itself against a running
pulse-ep service. They are not part of the Python test suite: they need MATLAB,
R and, for the clinical part, exports that cannot be distributed.

## What was run

Host: Apple M4, macOS 27.2.1. pulse-ep 0.7.1 (source tree of commit `4625396`), Python 3.14.6,
SQLAlchemy 2.0.59. Run on 5 December 2026. PostgreSQL 16.13 in a Docker container on the same host. The
service was `pulse-ep-server` (one process) on the loopback interface, initialised
with `pulse-ep-init`. MATLAB 26.1.0.3346908 (R2026a) Update 5. R 4.6.1 with httr2
1.3.0 and jsonlite 2.0.0. OpenEP: `openep-core` at commit
`c80852140349cec77ff7964bcf7945aaf0b737d7`.

| Run | Script | Data | Result file |
|---|---|---|---|
| MATLAB client tests | `run_matlab_tests.m` runs `tests/matlab/test_client.m` | four synthetic control studies (`tests/matlab/seed_test_database.py`) | `results/matlab_results.json` |
| R client, request construction | `tests/r/test_area_methods.R` | mocked responses | exit status 0 |
| R client over authenticated HTTP | `tests/r/verify_http_areas.py` | the two public fixtures | `results/r_http_areas_synthetic.csv` |
| OpenEP `getLowVoltageArea` against the service | `native_openep.m` | every stored map with a bipolar voltage field | `results/native_openep.json` |
| R client on the same maps | `clinical_r.R` | as above | `results/r_clinical_areas.csv` |
| Join of the three and timing of the area route | `clients_and_latency.py` | as above | `results/clients_clinical.json` |
| Import command on the clinical exports: time, memory, storage | `clinical_import.py` | the CARTO 3 study and the two EnSite X exports, three runs each, a new database per run | `results/clinical_import.json` |
| Native-surface audit of the CARTO reader | `tools/audit_native_surfaces.py carto ...` | 238 loose CARTO mesh files in 21 directories and the 12 mesh members of one study archive | `results/audit_carto_surfaces.json` |
| Format versions of the audited CARTO files | `carto_format_versions.py` | the 21 directories of loose CARTO exports | `results/carto_format_versions.json` |
| Native-surface audit of the EnSite X reader | `tools/audit_native_surfaces.py ensite ...` | one directory tree of unpacked EnSite X exports (DIF files in 24 directories), five ZIP archives inside it and two further export archives | `results/audit_ensite_surfaces.json` |
| Console build of those DIF files | `ensite_console_builds.py` | the same inputs | `results/ensite_console_builds.json` |

The MATLAB tests run against the packaged toolbox: `build_toolbox` writes the
`.mltbx`, the script unpacks it and puts the unpacked files on the path. It does
not install the toolbox, so an installation the user already has is left alone.
The toolbox file that was tested, `pulse_ep_matlab-0.7.1.mltbx`, has SHA-256
`0cad0407575d472232074d43ccbcc4d60731c10a79a00610a38fa27ee41cc89c`. A toolbox
file holds build times, so a rebuild from the same source has another checksum.
`client_resolves_to_packaged_toolbox` in the result file records that
`pulseep.Client` and `pe_load_map` resolved into the unpacked package.

The MATLAB client tests ran against a database that held the four synthetic
control studies only. For the clinical part a second database held, next to the synthetic controls, two
clinical EnSite X exports (five maps with a bipolar voltage field: one of 65,739
vertices and four on one surface of 70,399 vertices) and one clinical CARTO 3
study (twelve such maps of 10,076 to 13,545 vertices), imported with
`pulse-ep-import-ensite` and `pulse-ep-import-carto`. The exports are not
distributed. The result files contain vendor, vertex and triangle counts, areas
and timings; they contain no study or map names.

`results/clinical_import.json` lists the exports by their position on the command
line (`input`), which is not the numbering of the EnSite X exports elsewhere: input 1 is the CARTO 3
study (12 maps, 152,150 vertices in all, 1,934 acquisition points), input 2 the EnSite X
export with the 65,739-vertex map (clinical EnSite X export 2) (11 stored surfaces, 358,475 vertices in all,
3,282 points), input 3 the EnSite X export with four maps on one surface of 70,399
vertices (clinical EnSite X export 3; no point table). Median wall time of the import command over three
runs was 12.2 s, 8.3 s and 7.0 s, peak resident memory of the process 774, 678
and 650 MiB, and growth of the PostgreSQL relations 20,733,952 (20,725,760 to
20,750,336 over the three runs), 24,403,968 and 20,316,160 bytes. The CARTO 3
study was read from its 7-Zip archive, the EnSite X exports from ZIP archives. Waveforms were not imported in these runs.

`native_openep.m` fetches each map as OpenEP `userdata` through the MATLAB client
and calls `getArea(userdata)` and
`getLowVoltageArea(userdata,'method','map','type','bip','threshold',[0 0.5])`. It
compares the second value with the service's area for the same interval under the
`openep` rule without a distance mask.

The timing in `clients_clinical.json` is one first request and 30 further requests
per map and setting, sent by a separate client process over the loopback
interface to a single-process development server. It is not a load test.

## Reproducing

```sh
export PULSE_EP_NATIVE_WORK=/path/to/scratch        # holds the checkout as pulse-ep/
export PULSE_EP_BASE_URL=http://127.0.0.1:5057
export PULSE_EP_USERNAME=... PULSE_EP_PASSWORD=...
export PULSE_EP_TEST_CONFIG=/path/written/by/seed_test_database.py
matlab -batch "run_matlab_tests"      # then: matlab -batch "native_openep"
Rscript --vanilla "$PULSE_EP_NATIVE_WORK/pulse-ep/publication/native_clients/clinical_r.R" out/r_clinical_areas.csv
python clients_and_latency.py
```

`native_openep.m` expects `openep-core` checked out next to the pulse-ep checkout.
The scripts read and write under `$PULSE_EP_NATIVE_WORK/out`.

## Scope of the two native-surface audits

The CARTO audit read 238 loose mesh files in 21 export directories and the 12
mesh members of one study archive: 250 files, 22 of them byte-identical copies
of another, 228 distinct. All distinct mesh files carry the same format line
(`results/carto_format_versions.json`).

The EnSite X audit read one directory tree of unpacked exports held at the site
(DIF files in 24 directories), the five ZIP archives inside that tree and the
archives of two further exports: 149 files, 47 byte-identical copies, 102
distinct. The two further exports are clinical exports 2 and 3 of
`publication/clinical_ensite/`. Export 1 of that directory is not part of this
collection. Run on the three clinical exports alone, the same audit passes
their 13 distinct DIF files (`results/audit_ensite_three_exports.json`). The tree also holds five
multipart console backup sets (split compressed archives). The audit did not
open them and they are outside the counts.

All files of both audits come from one site. An audit shows that the importer
stores what the export file contains. It does not measure the accuracy of the
mapping system.

