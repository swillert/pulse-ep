# Run on a Windows 11 workstation

The source of tag `v0.7.2` (commit `4a1f3d3`) was installed from a Git checkout
and exercised on one Windows workstation on 5 December 2026, under an ordinary
account. Release 0.7.3 differs from that source in the version number only. The
run is a check that the documented steps work on Windows outside the hosted
test runner. It is one machine and one run.

Host: AMD Ryzen 9 9950X3D, 62 GB, Windows 11 Pro 10.0.26300. Python 3.13.2.
PostgreSQL 16.16 in a container (Docker Desktop 29.10.1). MATLAB R2026b Update 3.
R 4.6.2 with httr2 1.3.0 and jsonlite 2.0.0. `openep-core` at commit `c808521`.
ParaView 6.2.1 (MPI build) with Microsoft MPI.

| Step | Result |
|---|---|
| Test suite with the PostgreSQL tests (`PULSE_EP_TEST_DATABASE_URL` set) | 919 tests, 0 failed, 0 skipped |
| `pulse-ep-init` on an empty database | the settings file has one access-control entry, for the account that ran the command |
| End-to-end example (`examples/python/verify_synthetic_collection.py`) | 64 points, 30 low-voltage faces; 2.568303 and 2.568183 cm² as documented |
| R client over HTTP (`tests/r/verify_http_areas.py`) | 18 cases, 54 interval areas, largest difference from the service 0 |
| Service under waitress (`python -m waitress --listen=127.0.0.1:5057 --threads=8 pulse_ep.server.app:app`), MATLAB toolbox built and tested against it (`publication/native_clients/run_matlab_tests.m`) | 12 of 12 tests passed |
| OpenEP `getLowVoltageArea` on the two synthetic maps against that service (`native_openep.m`) | largest difference from the service 4.4 × 10⁻¹⁶ cm² |
| ParaView source plugin (`examples/paraview/pulse_ep_plugin.py`) loaded in `pvpython`, the two synthetic maps fetched from that service and rendered to an image | 962 vertices and 1,920 triangles per map, as in the REST reply; scalar values were not compared |
| Container image built from the `Dockerfile`, started with `docker compose` | services healthy; the image reports version 0.7.2; 60 of 60 authenticated requests answered with status 200; the two areas as above |
| `pulse-ep-create-user --password-stdin` with the password piped from PowerShell | account created, login succeeded |

In the suite the ZIP test ran with a directory junction, because the account may
not create symbolic links, and the quick benchmark ran its requests against
waitress.

Not checked on Windows itself: the clinical exports and the full benchmark. The
full benchmark archived in `publication/performance/` ran on this workstation in
Ubuntu under WSL 2, not in Windows.

Earlier runs on the same workstation: release 0.7.0 from its archive, which
found the defects that 0.7.1 corrects; release 0.7.1 (917 tests, 6 of them
skipped), which led to the changes of 0.7.2 (see the changelog); and the source
of commit `460692e`, shortly before tag `v0.7.2`, with the same results as
above and without ParaView, which then lacked Microsoft MPI.
