### CARTO 3

| Quantity | 962 vertices | 3,970 vertices | 16,130 vertices | 65,026 vertices |
| --- | ---: | ---: | ---: | ---: |
| Decode, s, median (min-max), n=5 | 0.044 (0.042-0.046) | 0.153 (0.150-0.180) | 0.581 (0.572-0.608) | 2.405 (2.363-2.493) |
| Write to PostgreSQL, s | 0.086 (0.084-0.091) | 0.283 (0.275-0.291) | 1.149 (1.124-1.161) | 4.354 (4.296-4.575) |
| Import = decode + write, s | 0.132 (0.127-0.136) | 0.434 (0.428-0.471) | 1.730 (1.707-1.768) | 6.847 (6.662-6.980) |
| Import command, whole process, s, n=3 | 2.29 (2.28-2.30) | 2.54 (2.54-2.59) | 3.79 (3.77-3.94) | 8.23 (8.21-8.34) |
| Resident memory before import, MiB | 393 | 393 | 394 | 399 |
| Peak resident memory after import, MiB | 399 | 410 | 457 | 628 |
| Peak above pre-import memory, MiB | 5.5 (5.5-5.6) | 17.0 (16.8-17.1) | 62.7 (62.4-63.3) | 228.8 (228.3-230.8) |
| Import command, peak resident memory, MiB | 398 | 405 | 452 | 632 |
| Relation growth, bytes (independent databases) | 319,488 | 778,240 | 2,613,248 | 10,035,200 |
| Relation growth, import command, bytes | 401,408 | 917,504 | 3,055,616 | 11,665,408 |
| Database size growth, bytes | 319,488 | 778,240 | 2,613,248 | 10,035,200 |
| Reload map with points from database, ms | 13 (13-14) | 71 (67-73) | 224 (220-231) | 912 (909-921) |
| Area on decoded arrays, first call, ms | 5.2 (4.6-6.3) | 6.2 (5.5-6.3) | 9.7 (9.5-10.0) | 25.1 (24.4-26.7) |
| Area on decoded arrays, warm, ms (p5-p95) | 1.5 (1.3-2.0) | 2.3 (2.3-3.4) | 6.1 (5.9-7.6) | 21.7 (21.2-23.5) |
| Area with 5 mm mask on decoded arrays, warm, ms (p5-p95) | 2.0 (2.0-2.2) | 4.5 (4.4-5.5) | 15.1 (14.8-18.7) | 61.2 (60.3-64.0) |
| REST study list, ms, warm median (p5-p95) | 1.7 (1.7-1.9) | 1.7 (1.6-1.9) | 1.7 (1.6-1.8) | 1.8 (1.6-1.9) |
| REST map list | 2.9 (2.8-3.2) | 2.9 (2.8-3.1) | 3.2 (3.0-3.4) | 3.4 (3.3-3.8) |
| REST point page (500 points) | 13 (12-29) | 42 (41-88) | 160 (145-209) | 636 (574-673) |
| REST raw map, mesh and fields | 30 (30-57) | 118 (113-169) | 539 (483-566) | 2,116 (2,036-2,203) |
| REST raw map, all components | 38 (37-77) | 146 (138-199) | 657 (637-688) | 2,598 (2,491-2,670) |
| - timed requests, n | 30 | 30 | 30 | 30 |
| - response, KiB | 243 | 1,022 | 4,221 | 17,267 |
| REST OpenEP export | 33 (31-62) | 123 (109-164) | 525 (503-560) | 2,063 (1,987-2,143) |
| REST area, triangle mean, no mask | 17 (15-30) | 50 (48-96) | 209 (190-257) | 889 (858-916) |
| REST area, triangle mean, 5 mm mask | 17 (15-29) | 52 (49-98) | 223 (197-281) | 941 (891-974) |
| - first request after server start, ms | 66 | 98 | 280 | 1,011 |
| - timed requests, n | 30 | 30 | 30 | 30 |
| Server resident memory after the area series, MiB (sum of 3 processes) | 838 | 834 | 866 | 938 |
| Server worker peak after the raw-map series, MiB | 412 | 426 | 476 | 684 |

### EnSite X

| Quantity | 962 vertices | 3,970 vertices | 16,130 vertices | 65,026 vertices |
| --- | ---: | ---: | ---: | ---: |
| Decode, s, median (min-max), n=5 | 0.009 (0.008-0.009) | 0.017 (0.016-0.017) | 0.050 (0.047-0.058) | 0.178 (0.175-0.195) |
| Write to PostgreSQL, s | 0.058 (0.057-0.064) | 0.180 (0.175-0.190) | 0.677 (0.647-0.709) | 2.617 (2.597-2.735) |
| Import = decode + write, s | 0.067 (0.065-0.073) | 0.197 (0.192-0.207) | 0.731 (0.694-0.759) | 2.792 (2.775-2.913) |
| Import command, whole process, s, n=3 | 2.20 (2.19-2.23) | 2.36 (2.34-2.40) | 2.84 (2.78-2.85) | 5.05 (4.89-5.10) |
| Resident memory before import, MiB | 393 | 393 | 393 | 393 |
| Peak resident memory after import, MiB | 396 | 403 | 428 | 526 |
| Peak above pre-import memory, MiB | 3.2 (3.2-3.2) | 9.7 (9.6-9.9) | 33.9 (33.8-35.0) | 133.5 (132.4-134.8) |
| Import command, peak resident memory, MiB | 396 | 400 | 422 | 520 |
| Relation growth, bytes (independent databases) | 262,144 | 483,328 | 1,417,216 | 5,513,216 |
| Relation growth, import command, bytes | 262,144 | 483,328 | 1,417,216, 1,425,408 | 5,513,216 |
| Database size growth, bytes | 262,144 | 483,328 | 1,417,216 | 5,513,216 |
| Reload map with points from database, ms | 8 (8-9) | 49 (46-51) | 120 (107-136) | 542 (517-550) |
| Area on decoded arrays, first call, ms | 4.8 (4.7-5.2) | 5.8 (5.6-6.2) | 9.6 (9.3-13.1) | 25.8 (24.8-27.0) |
| Area on decoded arrays, warm, ms (p5-p95) | 1.5 (1.4-1.8) | 2.4 (2.3-3.0) | 6.2 (6.0-7.0) | 22.1 (21.3-24.2) |
| Area with 5 mm mask on decoded arrays, warm, ms (p5-p95) | 2.1 (2.0-2.2) | 4.6 (4.5-5.6) | 15.5 (15.2-16.5) | 63.0 (61.8-65.8) |
| REST study list, ms, warm median (p5-p95) | 2.0 (1.7-2.1) | 1.7 (1.6-2.2) | 1.7 (1.6-1.8) | 1.7 (1.6-2.0) |
| REST map list | 2.8 (2.7-3.0) | 2.9 (2.7-3.1) | 3.1 (3.0-3.6) | 3.5 (3.2-3.9) |
| REST point page (500 points) | 9 (9-23) | 25 (25-69) | 95 (84-145) | 386 (318-407) |
| REST raw map, mesh and fields | 20 (19-32) | 70 (68-123) | 330 (279-348) | 1,292 (1,227-1,407) |
| REST raw map, all components | 27 (25-59) | 100 (86-142) | 430 (376-453) | 1,657 (1,581-1,763) |
| - timed requests, n | 30 | 30 | 30 | 30 |
| - response, KiB | 123 | 521 | 2,167 | 8,924 |
| REST OpenEP export | 26 (25-37) | 87 (85-141) | 413 (364-435) | 1,625 (1,586-1,702) |
| REST area, triangle mean, no mask | 11 (11-23) | 32 (30-79) | 123 (113-188) | 576 (524-597) |
| REST area, triangle mean, 5 mm mask | 12 (12-27) | 34 (32-82) | 129 (124-191) | 603 (556-634) |
| - first request after server start, ms | 59 | 81 | 200 | 677 |
| - timed requests, n | 30 | 30 | 30 | 30 |
| Server resident memory after the area series, MiB (sum of 3 processes) | 837 | 831 | 851 | 909 |
| Server worker peak after the raw-map series, MiB | 410 | 414 | 450 | 585 |
