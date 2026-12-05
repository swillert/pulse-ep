### CARTO 3

| Quantity | 962 vertices | 3,970 vertices | 16,130 vertices | 65,026 vertices |
| --- | ---: | ---: | ---: | ---: |
| Decode, s, median (min-max), n=5 | 0.022 (0.021-0.023) | 0.073 (0.071-0.077) | 0.287 (0.282-0.293) | 1.190 (1.165-1.200) |
| Write to PostgreSQL, s | 0.051 (0.050-0.057) | 0.161 (0.157-0.183) | 0.739 (0.681-1.003) | 2.808 (2.740-2.929) |
| Import = decode + write, s | 0.072 (0.071-0.080) | 0.235 (0.230-0.254) | 1.033 (0.963-1.290) | 3.998 (3.939-4.109) |
| Import command, whole process, s, n=3 | 1.50 (1.49-1.50) | 1.71 (1.67-1.76) | 2.40 (2.34-2.44) | 5.14 (5.04-5.18) |
| Resident memory before import, MiB | 360 | 360 | 361 | 366 |
| Peak resident memory after import, MiB | 366 | 378 | 424 | 595 |
| Peak above pre-import memory, MiB | 5.8 (5.8-5.8) | 17.3 (16.8-17.4) | 62.7 (62.6-62.8) | 229.2 (228.3-230.9) |
| Import command, peak resident memory, MiB | 365 | 372 | 418 | 598 |
| Relation growth, bytes (independent databases) | 319,488 | 778,240 | 2,613,248 | 10,035,200 |
| Relation growth, import command, bytes | 401,408 | 917,504 | 3,055,616 | 11,665,408, 11,689,984 |
| Database size growth, bytes | 319,488 | 778,240 | 2,613,248 | 10,035,200 |
| Reload map with points from database, ms | 8 (8-8) | 45 (44-46) | 137 (130-162) | 552 (546-570) |
| Area on decoded arrays, first call, ms | 3.4 (3.2-3.6) | 3.9 (3.8-7.8) | 6.4 (6.3-14.9) | 15.1 (15.0-33.4) |
| Area on decoded arrays, warm, ms (p5-p95) | 0.6 (0.6-0.8) | 1.2 (1.1-1.3) | 3.3 (3.2-4.3) | 12.2 (11.7-14.1) |
| Area with 5 mm mask on decoded arrays, warm, ms (p5-p95) | 1.0 (0.9-1.1) | 2.5 (2.5-2.7) | 8.9 (8.8-11.0) | 36.6 (36.2-37.5) |
| REST study list, ms, warm median (p5-p95) | 1.6 (1.6-1.8) | 1.7 (1.6-1.8) | 1.6 (1.6-1.8) | 1.6 (1.5-1.9) |
| REST map list | 2.5 (2.4-2.8) | 2.5 (2.4-2.6) | 2.6 (2.5-2.8) | 2.8 (2.7-3.0) |
| REST point page (500 points) | 8 (8-19) | 24 (23-61) | 96 (90-143) | 396 (347-407) |
| REST raw map, mesh and fields | 18 (18-40) | 66 (64-109) | 323 (278-337) | 1,266 (1,212-1,323) |
| REST raw map, all components | 23 (22-58) | 82 (77-121) | 394 (390-403) | 1,579 (1,491-1,623) |
| - timed requests, n | 30 | 30 | 30 | 30 |
| - response, KiB | 243 | 1,022 | 4,221 | 17,267 |
| REST OpenEP export | 19 (18-41) | 63 (60-102) | 297 (294-306) | 1,213 (1,196-1,238) |
| REST area, triangle mean, no mask | 10 (9-23) | 28 (27-65) | 118 (108-162) | 545 (508-579) |
| REST area, triangle mean, 5 mm mask | 10 (10-18) | 30 (28-67) | 127 (116-170) | 569 (532-593) |
| - first request after server start, ms | 37 | 58 | 166 | 597 |
| - timed requests, n | 30 | 30 | 30 | 30 |
| Server resident memory after the area series, MiB (sum of 3 processes) | 780 | 787 | 818 | 891 |
| Server worker peak after the raw-map series, MiB | 384 | 397 | 453 | 659 |

### EnSite X

| Quantity | 962 vertices | 3,970 vertices | 16,130 vertices | 65,026 vertices |
| --- | ---: | ---: | ---: | ---: |
| Decode, s, median (min-max), n=5 | 0.005 (0.005-0.005) | 0.009 (0.009-0.011) | 0.026 (0.025-0.031) | 0.097 (0.094-0.102) |
| Write to PostgreSQL, s | 0.036 (0.034-0.039) | 0.101 (0.099-0.115) | 0.382 (0.368-0.484) | 1.685 (1.633-1.784) |
| Import = decode + write, s | 0.041 (0.039-0.044) | 0.109 (0.108-0.125) | 0.408 (0.394-0.514) | 1.778 (1.727-1.886) |
| Import command, whole process, s, n=3 | 1.53 (1.47-1.54) | 1.57 (1.55-1.68) | 1.86 (1.81-2.02) | 3.18 (3.16-3.37) |
| Resident memory before import, MiB | 360 | 360 | 360 | 360 |
| Peak resident memory after import, MiB | 363 | 370 | 395 | 493 |
| Peak above pre-import memory, MiB | 3.3 (3.3-3.3) | 9.9 (9.1-9.9) | 34.5 (33.7-34.7) | 133.4 (132.9-133.5) |
| Import command, peak resident memory, MiB | 362 | 365 | 388 | 487 |
| Relation growth, bytes (independent databases) | 262,144 | 483,328 | 1,417,216 | 5,513,216 |
| Relation growth, import command, bytes | 262,144 | 483,328 | 1,417,216 | 5,513,216, 5,529,600 |
| Database size growth, bytes | 262,144 | 483,328 | 1,417,216 | 5,513,216 |
| Reload map with points from database, ms | 6 (5-6) | 35 (34-35) | 63 (61-67) | 335 (321-348) |
| Area on decoded arrays, first call, ms | 3.2 (3.2-4.5) | 4.0 (3.8-4.2) | 6.2 (6.0-6.4) | 15.4 (15.0-16.0) |
| Area on decoded arrays, warm, ms (p5-p95) | 0.7 (0.6-0.8) | 1.2 (1.1-1.3) | 3.3 (3.2-3.5) | 12.2 (11.8-13.4) |
| Area with 5 mm mask on decoded arrays, warm, ms (p5-p95) | 1.0 (0.9-1.2) | 2.6 (2.5-2.7) | 9.1 (8.9-9.3) | 37.7 (37.1-38.8) |
| REST study list, ms, warm median (p5-p95) | 1.6 (1.5-1.8) | 1.6 (1.5-1.7) | 1.6 (1.5-1.8) | 1.6 (1.5-1.8) |
| REST map list | 2.5 (2.4-2.6) | 2.5 (2.4-2.6) | 2.5 (2.5-2.9) | 2.7 (2.6-2.9) |
| REST point page (500 points) | 6 (6-16) | 15 (14-52) | 50 (47-96) | 241 (181-253) |
| REST raw map, mesh and fields | 12 (11-21) | 39 (37-78) | 198 (158-204) | 758 (722-823) |
| REST raw map, all components | 16 (15-36) | 52 (50-93) | 251 (212-262) | 1,016 (957-1,044) |
| - timed requests, n | 30 | 30 | 30 | 30 |
| - response, KiB | 123 | 521 | 2,167 | 8,924 |
| REST OpenEP export | 15 (15-24) | 47 (46-88) | 233 (188-245) | 944 (889-989) |
| REST area, triangle mean, no mask | 7 (7-20) | 18 (17-54) | 68 (64-112) | 350 (307-361) |
| REST area, triangle mean, 5 mm mask | 8 (7-18) | 20 (19-58) | 74 (71-117) | 374 (334-388) |
| - first request after server start, ms | 39 | 49 | 120 | 413 |
| - timed requests, n | 30 | 30 | 30 | 30 |
| Server resident memory after the area series, MiB (sum of 3 processes) | 779 | 785 | 808 | 848 |
| Server worker peak after the raw-map series, MiB | 382 | 388 | 426 | 560 |
