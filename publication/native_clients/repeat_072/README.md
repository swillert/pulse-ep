# Earlier examples repeated with release 0.7.2

The first submission of the SoftwareX article showed one clinical CARTO 3 map in
five interfaces, a surface-region query, point-linked electrograms and a set of
OpenEP checks, all made with releases up to 0.6.0. They were run again on
21 November 2026 with release 0.7.0 and on 5 December 2026 with releases 0.7.1
and 0.7.2 (the latter at the source tree of commit `6a5b18a`; Apple M4, macOS 27.2.1, Python 3.14.6,
PostgreSQL 16.13 in a container, MATLAB R2026a Update 5, R 4.6.1, ParaView 6.1.1,
`openep-core` at commit `c808521`). The files here are those of the run with 0.7.2. Every
count and value equals that of the earlier runs; their files are in the source
archives of releases 0.7.0 and 0.7.1 under `publication/native_clients/repeat_070/`
and `repeat_071/`. The clinical export is not
distributed; the result files hold counts and aggregate values and no study,
map or file names.

| Result file | What was run | Result |
|---|---|---|
| `results/five_clients.txt` | The stored CARTO map fetched by the ParaView source plugin (`pvpython`), the MATLAB functions, the R client, a Python REST call, the notebook and the web viewer | 13,545 vertices and 26,891 triangles in each client that reports counts |
| `results/payload_060_vs_072.json` | The raw mesh response (`/get_mesh_data`, `representation=raw`) for that map from release 0.6.0 and from release 0.7.2, each after its own import of the same export | vertices, triangles, the four surface fields and the 941 point positions identical |
| `results/geodesic-roi-072.json` | The surface-region example (`publication/surface_roi`, figure script of the article's supplementary archive) | 238 vertices, median 3.59968 mV; summary equal to that of the first submission; the rendered figure is pixel-identical |
| `results/carto-waveform-example-072.json` | `examples/python/plot_point_waveforms.py` on one acquisition point | 2,500 samples, 78 channels, 1 kHz, gain 0.003 mV per count, mapping annotation 31 ms before the reference, download equal to the stored Parquet file; the rendered figure is pixel-identical to that of the first submission |
| `results/paraview_synthetic_072.json` | ParaView 6.1.1: source plugin loaded, both synthetic maps fetched and rendered | 962 vertices and 1,920 triangles per map; largest vertex scalar difference from the REST payload 0 mV |
| `results/openep_demo_clinical_carto.txt` | `examples/matlab/openep_demo.m` on the CARTO map with 13,545 vertices: OpenEP `getArea`, `getMeanVoltage`, `getLowVoltageArea`, `drawMap` | 215.392039 cm2, 1.844365 mV, 46.571819 cm2; the map was drawn |
| `results/signals_072.json` | `run_signals.m`: all 12 maps of the clinical CARTO study, imported with their recordings by `pulse-ep-import-carto --waveforms` (1,934 points, 851 recording files); OpenEP `getEgmsAtPoints`, `getActivationTime` (method `nleo`) and `getElectrogramDuration` | every point of every map has a bipolar trace of 2,500 samples at 1 kHz; the accessor returned the exported array on each map; activation time and duration were returned for three points per map |
| `results/ablation_boundary_controls.json` | `seed_edges.py` and `check_edges.m`: five synthetic maps with zero to three points and ablation markers, `pe_openep_ablation_area` at radii 0.001, 5 and 50 mm against triangle areas computed in the script | 5 of 5 passed |

Not repeated with releases 0.7.0 to 0.7.2: the conduction-velocity helper
(`pe_openep_conduction_velocity`) and the EnSite DxL point-only case of the
earlier OpenEP audit.

Panels A to C of the article's client figure were made again as the applications'
own output: the ParaView render view saved by `SaveScreenshot`, the MATLAB figure
written by `exportgraphics` and the R histogram written by the `png` device
(`paraview_panel.sh`, `r_panel.sh`). They show no window frame, unlike the window
captures of the first submission.

Scripts: `five_clients.sh`, `browser_panels.sh`, `web_panel.sh`, `compare_060.sh`,
`repeat_waveform.py`, `full_import.sh`, `openep_signals.sh`, `run_signals.m`,
`seed_edges.py`, `check_edges.m`, `paraview_panel.sh`, `r_panel.sh`. They are the commands as run, with the scratch directory, the scripts of the first submission and the
OpenEP checkout given by environment variables. `five_clients.sh`, `browser_panels.sh`, `web_panel.sh`
and `compare_060.sh` call the demonstration server and capture scripts of the
supplementary archive of the first submission (`revision/scripts`), which
import one map of the export under neutral names. Since release 0.7.0 only
administrators can create colormaps over REST, so the presets are seeded with
`pulse-ep-populate-colormaps`; and the web capture places the camera at 68
instead of 125 units.

The panels made on 5 December are pixel-identical to those of 21 November, as are
the surface-region and electrogram figures.

Since the run with 0.7.1, in `full_import.sh` the server is started on the port the script names (the
settings `PULSE_EP_HOST` and `PULSE_EP_PORT`; the command-line options of the
November script had no effect and the server had listened on its default port),
and `openep_signals.sh` addresses that port.

The suite on this host: 919 tests, all passed, none skipped.
