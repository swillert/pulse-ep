### CARTO 3

| Quantity | 962 vertices | 3,970 vertices | 16,130 vertices | 65,026 vertices |
| --- | ---: | ---: | ---: | ---: |
| Decode, s, median (min-max), n=5 | 0.045 (0.043-0.061) | 0.247 (0.230-0.336) | 0.731 (0.650-0.851) | 2.713 (2.269-2.846) |
| Write to PostgreSQL, s | 0.174 (0.154-0.199) | 0.400 (0.315-0.428) | 1.175 (1.056-1.327) | 4.879 (4.649-5.622) |
| Import = decode + write, s | 0.222 (0.215-0.242) | 0.647 (0.544-0.764) | 1.942 (1.706-2.030) | 7.592 (7.031-8.382) |
| Import command, whole process, s, n=3 | 3.11 (3.08-3.19) | 3.47 (3.11-3.69) | 4.52 (4.49-4.85) | 10.03 (9.81-10.86) |
| Resident memory before import, MiB | 388 | 388 | 389 | 393 |
| Peak resident memory after import, MiB | 393 | 405 | 452 | 641 |
| Peak above pre-import memory, MiB | 5.5 (5.4-5.5) | 16.9 (16.7-16.9) | 62.8 (62.6-63.3) | 247.6 (246.5-248.1) |
| Import command, peak resident memory, MiB | 396 | 404 | 447 | 628 |
| Relation growth, bytes (independent databases) | 319,488 | 778,240 | 2,613,248 | 10,035,200 |
| Relation growth, import command, bytes | 401,408 | 917,504 | 3,055,616 | 11,665,408 |
| Database size growth, bytes | 319,488 | 778,240 | 2,613,248 | 10,035,200 |
| Reload map with points from database, ms | 16 (12-20) | 62 (47-78) | 222 (212-272) | 1,291 (1,167-1,479) |
| Area on decoded arrays, first call, ms | 5.2 (5.2-5.8) | 7.5 (7.2-8.4) | 11.4 (11.4-14.8) | 32.9 (29.8-41.5) |
| Area on decoded arrays, warm, ms (p5-p95) | 1.5 (1.5-1.9) | 3.4 (2.7-4.0) | 7.2 (6.9-10.3) | 26.4 (24.2-31.3) |
| Area with 5 mm mask on decoded arrays, warm, ms (p5-p95) | 2.4 (2.2-2.8) | 6.9 (5.4-8.1) | 19.7 (18.0-27.6) | 78.5 (74.2-106.6) |
| REST study list, ms, warm median (p5-p95) | 2.2 (2.0-2.7) | 1.8 (1.6-2.4) | 2.3 (1.8-3.8) | 1.7 (1.5-2.2) |
| REST map list | 4.0 (3.3-4.5) | 4.0 (3.6-5.0) | 4.8 (3.7-6.0) | 4.7 (3.7-5.4) |
| REST point page (500 points) | 18 (13-20) | 61 (44-162) | 209 (153-309) | 922 (776-1,109) |
| REST raw map, mesh and fields | 53 (34-113) | 221 (140-355) | 667 (629-888) | 3,467 (3,175-3,765) |
| REST raw map, all components | 72 (47-132) | 217 (167-291) | 917 (809-1,156) | 4,083 (3,547-4,576) |
| - timed requests, n | 30 | 30 | 30 | 10 |
| - response, KiB | 243 | 1,022 | 4,221 | 17,267 |
| REST OpenEP export | 38 (33-60) | 217 (135-244) | 652 (594-755) | 2,894 (2,647-3,004) |
| REST area, triangle mean, no mask | 24 (17-28) | 56 (51-157) | 291 (199-436) | 1,241 (1,106-1,459) |
| REST area, triangle mean, 5 mm mask | 23 (18-28) | 72 (60-193) | 311 (223-446) | 1,277 (1,159-1,523) |
| - first request after server start, ms | 77 | 143 | 286 | 1,266 |
| - timed requests, n | 30 | 30 | 30 | 30 |
| Server resident memory after the area series, MiB (sum of 3 processes) | 824 | 832 | 863 | 979 |
| Server worker peak after the raw-map series, MiB | 408 | 421 | 478 | 764 |

### EnSite X

| Quantity | 962 vertices | 3,970 vertices | 16,130 vertices | 65,026 vertices |
| --- | ---: | ---: | ---: | ---: |
| Decode, s, median (min-max), n=5 | 0.008 (0.008-0.011) | 0.018 (0.016-0.025) | 0.141 (0.130-0.166) | 0.325 (0.274-0.379) |
| Write to PostgreSQL, s | 0.152 (0.139-0.188) | 0.315 (0.264-0.360) | 0.748 (0.704-0.765) | 3.039 (2.777-3.142) |
| Import = decode + write, s | 0.161 (0.146-0.196) | 0.331 (0.286-0.377) | 0.890 (0.835-0.914) | 3.338 (3.156-3.467) |
| Import command, whole process, s, n=3 | 3.21 (2.77-3.32) | 2.97 (2.88-3.02) | 3.78 (3.77-3.83) | 6.54 (6.08-6.55) |
| Resident memory before import, MiB | 388 | 388 | 388 | 388 |
| Peak resident memory after import, MiB | 391 | 398 | 422 | 520 |
| Peak above pre-import memory, MiB | 3.2 (3.1-3.2) | 9.7 (9.6-9.8) | 34.5 (33.6-34.6) | 132.5 (131.3-133.4) |
| Import command, peak resident memory, MiB | 393 | 397 | 417 | 515 |
| Relation growth, bytes (independent databases) | 262,144 | 483,328 | 1,417,216 | 5,513,216 |
| Relation growth, import command, bytes | 262,144 | 483,328 | 1,417,216 | 5,513,216 |
| Database size growth, bytes | 262,144 | 483,328 | 1,417,216 | 5,513,216 |
| Reload map with points from database, ms | 11 (8-14) | 39 (28-43) | 132 (121-136) | 755 (716-864) |
| Area on decoded arrays, first call, ms | 6.3 (5.4-7.2) | 7.0 (6.8-8.7) | 14.0 (11.3-15.0) | 33.4 (30.2-44.8) |
| Area on decoded arrays, warm, ms (p5-p95) | 1.9 (1.5-2.5) | 3.2 (2.6-4.0) | 8.3 (6.9-9.7) | 25.7 (24.7-32.3) |
| Area with 5 mm mask on decoded arrays, warm, ms (p5-p95) | 3.0 (2.3-3.9) | 6.9 (5.5-9.1) | 27.0 (18.9-29.3) | 85.5 (77.0-114.2) |
| REST study list, ms, warm median (p5-p95) | 1.9 (1.7-2.1) | 2.1 (2.0-2.4) | 1.7 (1.6-2.1) | 2.0 (1.6-2.4) |
| REST map list | 4.0 (3.5-4.7) | 4.0 (3.4-4.5) | 3.4 (3.3-6.7) | 4.6 (3.8-5.3) |
| REST point page (500 points) | 10 (9-14) | 32 (28-88) | 144 (87-272) | 520 (448-642) |
| REST raw map, mesh and fields | 28 (23-38) | 101 (84-190) | 439 (342-535) | 1,948 (1,766-2,128) |
| REST raw map, all components | 34 (29-49) | 177 (112-309) | 546 (493-769) | 2,454 (2,272-2,773) |
| - timed requests, n | 30 | 30 | 30 | 10 |
| - response, KiB | 123 | 520 | 2,167 | 8,924 |
| REST OpenEP export | 39 (25-47) | 100 (96-192) | 512 (428-601) | 2,184 (2,042-2,482) |
| REST area, triangle mean, no mask | 13 (12-17) | 52 (34-148) | 148 (120-255) | 740 (637-922) |
| REST area, triangle mean, 5 mm mask | 19 (13-24) | 52 (38-137) | 148 (133-235) | 870 (699-981) |
| - first request after server start, ms | 75 | 86 | 201 | 796 |
| - timed requests, n | 30 | 30 | 30 | 30 |
| Server resident memory after the area series, MiB (sum of 3 processes) | 822 | 828 | 850 | 913 |
| Server worker peak after the raw-map series, MiB | 406 | 415 | 451 | 595 |
