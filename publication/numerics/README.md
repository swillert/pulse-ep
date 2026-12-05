# Numerical experiments

Scripts and results behind the sections of the article on threshold contours,
correspondence errors and the comparison of the three area rules with OpenEP.
All results in this directory were produced with pulse-ep 0.7.2 (source tree of
commit `6a5b18a`, on Linux `460692e`): the public part on Linux, the clinical part on macOS, on
5 December 2026. Every value equals that obtained with releases 0.7.0 and 0.7.1.

## Public part

Needs pulse-ep with NumPy, SciPy, PyVista and Matplotlib; the independent
reference needs Node.js and no third-party package. Run from an empty directory:

```sh
python publication/numerics/sensitivity.py .          # analytic_area.csv, registration.csv, figure
node   publication/numerics/reference.mjs > reference.json
python publication/numerics/verify_reference.py . reference.json > independent_agreement.json
python publication/numerics/verify_precision.py precision_agreement.json
```

| File | Content |
| --- | --- |
| `analytic_area.csv` | 320 area estimates: 160 analytic voltage fields (field type, mesh spacing, phase), each with the triangle-mean and the contour estimate, against the analytic area |
| `registration.csv` | 40 conditions of a rigid shift between two samplings of one field: 20 with Euclidean and 20 with graph (Dijkstra) correspondence; RMSE and 95th percentile of the absolute voltage difference |
| `independent_agreement.json` | `reference.mjs` recomputes all 320 areas by polygon clipping and the 20 Euclidean conditions by a direct neighbour search, without pulse-ep or NumPy; largest differences |
| `precision_agreement.json` | contour integration against exact rational clipping on 30,000 synthetic triangles (fixed seed) |
| `numerical_sensitivity.pdf` | the figure of the article; panel C reads `clinical_area.json` |

`sensitivity.py` reads `clinical_area.json` from this directory for one panel of
the figure. The two CSV files and the two agreement files are byte-for-byte the
output of the commands above.

## Clinical part (not reproducible without the export)

`clinical_area.json` and `openep_verification.json` hold aggregates from two maps
of one clinical CARTO 3 study (13,545 vertices with 941 acquisition points;
10,076 vertices with 101 points). The export cannot be distributed. The files
contain counts, areas and differences and no names.

```sh
python publication/numerics/clinical_area.py /path/to/export clinical_area.json
python publication/numerics/validate_openep.py tests/fixtures/synthetic openep_verification.json \
       --clinical /path/to/export
```

`clinical_area.json`: per map and mask radius (none, 2, 5, 10, 20, 1000 mm) the
number of vertices with a value, the number of triangles with at least one
vertex without a value, and the 0-0.5 mV area by the triangle-mean rule, by
contour integration, by the `openep` rule of the package
(`production_openep_cm2`) and by a separate implementation of the OpenEP rule
written out in the script (`openep_rule_cm2`). The mask radius is the Euclidean
distance from a vertex to the nearest vertex onto which an acquisition point
projects.

`openep_verification.json`: 17 analytic one- and two-triangle cases for the
`openep` rule (values on a bound, a mean on a bound, missing vertices, masks);
the two synthetic fixtures and the two clinical maps against OpenEP's
`getLowVoltageArea` as run in MATLAB for the first submission
(`openep_archived_native.json`: OpenEP commit, MATLAB version, checksums of the
OpenEP source files and the four values); and the two clinical maps at seven
mask settings against distances and Heron areas computed independently in the
script.

`verify_openep.m` repeats the MATLAB comparison on MAT files written by
`clinical_area.py --private-mat-dir`. The run on 19 maps reported in the article
used `publication/native_clients/native_openep.m` instead; its results are in
`publication/native_clients/results/native_openep.json`.
