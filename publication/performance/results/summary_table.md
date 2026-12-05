### CARTO 3

| Quantity | 962 vertices | 3,970 vertices | 16,130 vertices | 65,026 vertices |
| --- | ---: | ---: | ---: | ---: |
| Decode, s, median (min-max), n=5 | 0.046 (0.043-0.050) | 0.179 (0.150-0.190) | 0.611 (0.584-0.649) | 2.517 (2.452-2.546) |
| Write to PostgreSQL, s | 0.084 (0.082-0.087) | 0.287 (0.276-0.308) | 1.173 (1.125-1.275) | 4.525 (4.418-4.683) |
| Import = decode + write, s | 0.132 (0.125-0.135) | 0.463 (0.439-0.466) | 1.781 (1.757-1.886) | 7.067 (6.870-7.167) |
| Import command, whole process, s, n=3 | 2.20 (2.18-2.21) | 2.59 (2.43-2.59) | 3.71 (3.62-3.81) | 8.56 (8.45-9.35) |
| Resident memory before import, MiB | 360 | 360 | 361 | 366 |
| Peak resident memory after import, MiB | 366 | 378 | 424 | 597 |
| Peak above pre-import memory, MiB | 5.7 (5.7-5.8) | 17.2 (17.0-17.6) | 62.7 (62.5-62.8) | 231.2 (229.8-231.9) |
| Import command, peak resident memory, MiB | 366 | 373 | 419 | 600 |
| Relation growth, bytes (independent databases) | 319,488 | 778,240 | 2,613,248 | 10,035,200 |
| Relation growth, import command, bytes | 401,408 | 917,504 | 3,055,616 | 11,665,408 |
| Database size growth, bytes | 319,488 | 778,240 | 2,613,248 | 10,035,200 |
| Reload map with points from database, ms | 13 (13-13) | 69 (67-73) | 220 (216-234) | 913 (888-922) |
| Area on decoded arrays, first call, ms | 4.8 (4.7-5.1) | 5.9 (5.6-6.1) | 10.1 (9.7-10.6) | 26.0 (25.5-27.4) |
| Area on decoded arrays, warm, ms (p5-p95) | 1.4 (1.4-1.9) | 2.4 (2.3-2.5) | 6.2 (6.0-7.7) | 21.8 (21.4-22.8) |
| Area with 5 mm mask on decoded arrays, warm, ms (p5-p95) | 2.1 (2.0-2.7) | 4.5 (4.5-4.8) | 15.2 (14.9-16.3) | 61.4 (60.2-64.8) |
| REST study list, ms, warm median (p5-p95) | 1.7 (1.6-1.8) | 1.7 (1.6-1.9) | 1.9 (1.6-2.2) | 1.7 (1.6-2.1) |
| REST map list | 2.8 (2.7-2.9) | 3.0 (2.8-3.6) | 3.1 (2.9-3.4) | 3.4 (3.3-3.7) |
| REST point page (500 points) | 13 (12-24) | 40 (39-82) | 158 (144-208) | 632 (579-722) |
| REST raw map, mesh and fields | 32 (31-56) | 117 (112-166) | 536 (481-571) | 2,076 (2,023-2,186) |
| REST raw map, all components | 42 (37-85) | 150 (138-195) | 650 (640-688) | 2,556 (2,491-2,676) |
| - timed requests, n | 30 | 30 | 30 | 30 |
| - response, KiB | 243 | 1,022 | 4,221 | 17,267 |
| REST OpenEP export | 32 (30-59) | 118 (110-175) | 514 (498-533) | 2,051 (1,987-2,132) |
| REST area, triangle mean, no mask | 16 (15-28) | 49 (46-96) | 204 (189-262) | 877 (862-916) |
| REST area, triangle mean, 5 mm mask | 16 (16-30) | 53 (49-96) | 217 (196-268) | 921 (894-949) |
| - first request after server start, ms | 60 | 98 | 287 | 988 |
| - timed requests, n | 30 | 30 | 30 | 30 |
| Server resident memory after the area series, MiB (sum of 3 processes) | 779 | 788 | 820 | 887 |
| Server worker peak after the raw-map series, MiB | 384 | 398 | 453 | 660 |

### EnSite X

| Quantity | 962 vertices | 3,970 vertices | 16,130 vertices | 65,026 vertices |
| --- | ---: | ---: | ---: | ---: |
| Decode, s, median (min-max), n=5 | 0.009 (0.008-0.012) | 0.017 (0.017-0.019) | 0.048 (0.047-0.061) | 0.178 (0.176-0.204) |
| Write to PostgreSQL, s | 0.060 (0.056-0.062) | 0.183 (0.173-0.194) | 0.683 (0.669-0.691) | 2.668 (2.618-2.678) |
| Import = decode + write, s | 0.069 (0.065-0.075) | 0.200 (0.191-0.213) | 0.731 (0.717-0.748) | 2.844 (2.796-2.878) |
| Import command, whole process, s, n=3 | 2.21 (2.13-2.22) | 2.30 (2.26-2.37) | 2.84 (2.76-2.89) | 5.07 (5.00-5.09) |
| Resident memory before import, MiB | 360 | 360 | 360 | 360 |
| Peak resident memory after import, MiB | 364 | 370 | 395 | 494 |
| Peak above pre-import memory, MiB | 3.3 (3.3-3.4) | 9.9 (9.8-9.9) | 34.8 (34.1-35.1) | 133.2 (131.9-134.4) |
| Import command, peak resident memory, MiB | 364 | 368 | 389 | 488 |
| Relation growth, bytes (independent databases) | 262,144 | 483,328 | 1,417,216 | 5,513,216 |
| Relation growth, import command, bytes | 262,144 | 483,328 | 1,417,216 | 5,513,216 |
| Database size growth, bytes | 262,144 | 483,328 | 1,417,216 | 5,513,216 |
| Reload map with points from database, ms | 8 (8-10) | 50 (48-55) | 110 (108-113) | 529 (519-548) |
| Area on decoded arrays, first call, ms | 5.4 (4.6-5.8) | 5.8 (5.7-7.8) | 9.6 (9.5-10.1) | 26.2 (25.4-26.8) |
| Area on decoded arrays, warm, ms (p5-p95) | 1.4 (1.4-1.6) | 2.4 (2.3-3.8) | 6.1 (6.0-6.6) | 22.4 (21.6-24.9) |
| Area with 5 mm mask on decoded arrays, warm, ms (p5-p95) | 2.2 (2.1-2.6) | 4.7 (4.6-5.1) | 15.6 (15.3-17.4) | 63.5 (62.2-70.6) |
| REST study list, ms, warm median (p5-p95) | 1.9 (1.7-2.0) | 1.8 (1.5-1.9) | 1.7 (1.6-1.9) | 1.6 (1.6-1.8) |
| REST map list | 2.9 (2.8-3.4) | 3.0 (2.8-3.4) | 2.9 (2.8-3.3) | 3.4 (3.2-3.6) |
| REST point page (500 points) | 9 (9-20) | 25 (24-69) | 93 (82-140) | 371 (325-387) |
| REST raw map, mesh and fields | 19 (19-28) | 68 (65-116) | 334 (284-363) | 1,276 (1,231-1,353) |
| REST raw map, all components | 26 (24-51) | 95 (85-140) | 412 (361-446) | 1,617 (1,571-1,702) |
| - timed requests, n | 30 | 30 | 30 | 30 |
| - response, KiB | 123 | 521 | 2,167 | 8,924 |
| REST OpenEP export | 25 (24-35) | 90 (85-136) | 412 (356-440) | 1,642 (1,625-1,678) |
| REST area, triangle mean, no mask | 11 (11-22) | 35 (32-82) | 124 (113-173) | 562 (513-577) |
| REST area, triangle mean, 5 mm mask | 13 (11-26) | 34 (32-79) | 142 (130-194) | 600 (551-628) |
| - first request after server start, ms | 57 | 79 | 266 | 685 |
| - timed requests, n | 30 | 30 | 30 | 30 |
| Server resident memory after the area series, MiB (sum of 3 processes) | 779 | 784 | 797 | 851 |
| Server worker peak after the raw-map series, MiB | 382 | 391 | 426 | 562 |
