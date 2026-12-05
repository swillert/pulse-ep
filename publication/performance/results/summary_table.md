### CARTO 3

| Quantity | 962 vertices | 3,970 vertices | 16,130 vertices | 65,026 vertices |
| --- | ---: | ---: | ---: | ---: |
| Decode, s, median (min-max), n=5 | 0.047 (0.042-0.058) | 0.157 (0.151-0.186) | 0.666 (0.646-0.686) | 2.613 (2.580-2.907) |
| Write to PostgreSQL, s | 0.090 (0.082-0.137) | 0.327 (0.274-0.396) | 1.289 (1.179-1.443) | 5.129 (4.922-5.234) |
| Import = decode + write, s | 0.137 (0.126-0.195) | 0.507 (0.425-0.546) | 1.935 (1.865-2.126) | 7.750 (7.502-8.141) |
| Import command, whole process, s, n=3 | 2.43 (2.39-2.46) | 2.82 (2.76-2.87) | 4.15 (4.13-4.18) | 9.48 (9.35-9.72) |
| Resident memory before import, MiB | 361 | 361 | 362 | 366 |
| Peak resident memory after import, MiB | 366 | 378 | 425 | 595 |
| Peak above pre-import memory, MiB | 5.7 (5.7-5.8) | 17.4 (17.0-17.5) | 63.0 (62.7-63.8) | 229.0 (227.8-231.6) |
| Import command, peak resident memory, MiB | 366 | 372 | 419 | 600 |
| Relation growth, bytes (independent databases) | 319,488 | 778,240 | 2,613,248 | 10,035,200 |
| Relation growth, import command, bytes | 401,408 | 917,504 | 3,055,616 | 11,665,408 |
| Database size growth, bytes | 319,488 | 778,240 | 2,613,248 | 10,035,200 |
| Reload map with points from database, ms | 13 (13-21) | 75 (69-102) | 230 (217-288) | 1,005 (982-1,073) |
| Area on decoded arrays, first call, ms | 5.0 (4.8-6.9) | 6.6 (5.7-8.5) | 10.0 (9.5-11.8) | 26.3 (25.0-27.3) |
| Area on decoded arrays, warm, ms (p5-p95) | 1.5 (1.4-2.1) | 2.4 (2.3-3.5) | 6.4 (6.0-7.4) | 23.1 (21.7-28.0) |
| Area with 5 mm mask on decoded arrays, warm, ms (p5-p95) | 2.2 (2.0-2.9) | 4.6 (4.4-5.8) | 15.7 (14.9-18.6) | 66.7 (60.3-79.0) |
| REST study list, ms, warm median (p5-p95) | 1.8 (1.7-2.2) | 1.6 (1.5-1.9) | 1.8 (1.7-1.8) | 1.8 (1.6-1.9) |
| REST map list | 3.0 (2.9-3.7) | 3.3 (3.0-4.4) | 3.4 (3.1-4.7) | 3.4 (3.3-3.6) |
| REST point page (500 points) | 15 (13-27) | 43 (39-87) | 177 (150-250) | 691 (599-787) |
| REST raw map, mesh and fields | 36 (31-73) | 148 (112-211) | 599 (503-638) | 2,401 (2,203-2,511) |
| REST raw map, all components | 54 (40-100) | 188 (142-250) | 740 (672-863) | 2,900 (2,682-3,099) |
| - timed requests, n | 30 | 30 | 30 | 30 |
| - response, KiB | 243 | 1,022 | 4,221 | 17,267 |
| REST OpenEP export | 33 (31-71) | 135 (110-209) | 572 (516-669) | 2,242 (2,144-2,418) |
| REST area, triangle mean, no mask | 19 (15-31) | 66 (49-100) | 248 (192-321) | 982 (906-1,126) |
| REST area, triangle mean, 5 mm mask | 19 (16-34) | 55 (50-117) | 259 (205-329) | 1,029 (953-1,123) |
| - first request after server start, ms | 61 | 129 | 278 | 1,074 |
| - timed requests, n | 30 | 30 | 30 | 30 |
| Server resident memory after the area series, MiB (sum of 3 processes) | 779 | 787 | 819 | 888 |
| Server worker peak after the raw-map series, MiB | 383 | 398 | 453 | 660 |

### EnSite X

| Quantity | 962 vertices | 3,970 vertices | 16,130 vertices | 65,026 vertices |
| --- | ---: | ---: | ---: | ---: |
| Decode, s, median (min-max), n=5 | 0.009 (0.008-0.012) | 0.017 (0.017-0.027) | 0.053 (0.049-0.065) | 0.204 (0.183-0.255) |
| Write to PostgreSQL, s | 0.061 (0.057-0.070) | 0.193 (0.178-0.202) | 0.791 (0.708-0.886) | 3.025 (2.999-3.230) |
| Import = decode + write, s | 0.071 (0.066-0.082) | 0.210 (0.195-0.224) | 0.846 (0.771-0.935) | 3.212 (3.201-3.485) |
| Import command, whole process, s, n=3 | 2.37 (2.32-2.40) | 2.60 (2.58-2.64) | 3.17 (3.06-3.20) | 5.42 (5.41-5.65) |
| Resident memory before import, MiB | 361 | 361 | 361 | 361 |
| Peak resident memory after import, MiB | 364 | 371 | 396 | 494 |
| Peak above pre-import memory, MiB | 3.3 (3.3-3.4) | 9.9 (9.6-10.0) | 34.8 (34.1-35.0) | 133.5 (132.7-134.7) |
| Import command, peak resident memory, MiB | 363 | 368 | 390 | 488 |
| Relation growth, bytes (independent databases) | 262,144 | 483,328 | 1,417,216 | 5,513,216 |
| Relation growth, import command, bytes | 262,144 | 483,328 | 1,417,216 | 5,513,216 |
| Database size growth, bytes | 262,144 | 483,328 | 1,417,216 | 5,513,216 |
| Reload map with points from database, ms | 9 (8-14) | 51 (49-57) | 115 (113-124) | 571 (548-687) |
| Area on decoded arrays, first call, ms | 5.2 (4.8-5.3) | 6.1 (5.6-7.2) | 9.7 (9.5-11.4) | 29.8 (26.3-35.2) |
| Area on decoded arrays, warm, ms (p5-p95) | 1.5 (1.4-1.7) | 2.5 (2.3-3.0) | 6.2 (6.0-8.1) | 23.1 (21.5-28.4) |
| Area with 5 mm mask on decoded arrays, warm, ms (p5-p95) | 2.3 (2.1-2.8) | 4.8 (4.6-5.6) | 15.9 (15.1-18.5) | 65.2 (62.9-72.5) |
| REST study list, ms, warm median (p5-p95) | 1.8 (1.7-1.9) | 1.7 (1.7-1.8) | 1.8 (1.7-1.9) | 2.1 (1.9-2.9) |
| REST map list | 3.3 (3.0-4.3) | 3.3 (3.0-4.0) | 3.7 (3.1-5.0) | 4.2 (3.5-5.1) |
| REST point page (500 points) | 10 (9-23) | 28 (24-79) | 100 (84-172) | 418 (335-483) |
| REST raw map, mesh and fields | 21 (19-37) | 73 (67-139) | 348 (305-403) | 1,417 (1,289-1,563) |
| REST raw map, all components | 33 (27-64) | 105 (87-159) | 454 (404-547) | 1,809 (1,683-1,981) |
| - timed requests, n | 30 | 30 | 30 | 30 |
| - response, KiB | 123 | 521 | 2,167 | 8,924 |
| REST OpenEP export | 30 (26-44) | 113 (85-171) | 445 (390-525) | 1,772 (1,658-2,007) |
| REST area, triangle mean, no mask | 12 (11-24) | 35 (31-80) | 148 (117-210) | 620 (564-707) |
| REST area, triangle mean, 5 mm mask | 13 (11-29) | 42 (36-92) | 161 (124-228) | 641 (604-728) |
| - first request after server start, ms | 72 | 88 | 232 | 714 |
| - timed requests, n | 30 | 30 | 30 | 30 |
| Server resident memory after the area series, MiB (sum of 3 processes) | 779 | 785 | 804 | 853 |
| Server worker peak after the raw-map series, MiB | 382 | 391 | 427 | 562 |
