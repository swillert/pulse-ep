# A map result joined to a table kept outside pulse-ep

`link_visit_table.py` imports the two synthetic fixtures, gives each map a research
visit code and a cohort label as attributes, then selects the cohort from the
database, computes the 0-0.5 mV area of the bipolar field on every selected map
(`openep` rule, no distance mask) and joins each result to the BMI of its visit in
`research_bmi.csv`. The rows of that file are in the opposite order to the
enrolment file, so the join cannot succeed by position.

The BMI values are invented. The example shows that one area definition can be
applied to a selected set of maps and joined to a variable recorded elsewhere. It
says nothing about BMI and low-voltage area.

```sh
createdb pulse_linked            # an empty database; the script creates the schema
python publication/linked_analysis/link_visit_table.py \
       --database-url postgresql://user@localhost/pulse_linked --out result.json
```

`result.json` is the output with pulse-ep 0.7.0 on PostgreSQL 16:

| Visit | Vendor | BMI (kg/m²) | Faces in interval | Area (cm²) |
| --- | --- | ---: | ---: | ---: |
| SYN-V001 | CARTO 3 | 24.6 | 30 | 2.568303 |
| SYN-V002 | EnSite X | 31.2 | 30 | 2.568183 |

The script recomputes each area from the triangle geometry and stops if it differs
from the library result by more than 1e-10 cm². The unit of observation is one map:
two maps of one visit give two rows with the same BMI. A map without a visit row,
a visit listed twice, an empty visit code, a map listed twice and a BMI that is not
a positive number are errors (`test_linkage.py`).
