# Voltage in a surface neighbourhood

`surface_roi.py` is the example of the article's section on surface-based
analysis: a Python client retrieves the raw mesh and the bipolar voltage of one
stored map over REST, keeps the largest connected component, chooses an origin
from the geometry alone and selects the vertices within an approximate 10 mm
surface distance by the heat method (`potpourri3d`, which is not a dependency of
pulse-ep).

`surface_roi.json` is its output for the clinical CARTO 3 map with 13,545
vertices, run with pulse-ep 0.7.0 on PostgreSQL 16.13 (Apple M4): the largest of
two components has 13,532 vertices; 238 vertices lie within 10 mm of the origin;
their bipolar voltage has a median of 3.60 mV and an interquartile range of 2.82
to 4.65 mV. The map cannot be distributed. On another map, the synthetic
fixtures included, the script selects another region.

The origin is a reproducible demonstration point, not an anatomical landmark,
and the selected values have no clinical interpretation.
