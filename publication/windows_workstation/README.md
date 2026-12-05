# Run on a Windows 11 workstation

Release 0.7.1 was installed and exercised on one Windows workstation on
5 December 2026, from a Git checkout of commit `4625396`. The run is a check
that the documented steps work on Windows outside the hosted test runner. It
is one machine and one run.

Host: AMD Ryzen 9 9950X3D, 62 GB, Windows 11 Pro 10.0.26300. Python 3.13.2,
SQLAlchemy 2.0.59. PostgreSQL 16.16 in a container (Docker Desktop 29.10.1).
MATLAB R2026b Update 3. R 4.6.2 with httr2 1.3.0 and jsonlite 2.0.0.
`openep-core` at commit `c808521`.

| Step | Result |
|---|---|
| Test suite with the PostgreSQL tests (`PULSE_EP_TEST_DATABASE_URL` set) | 917 tests, 0 failed, 6 skipped |
| End-to-end example (`examples/verify.sh` steps: initialise, import both synthetic exports, query) | 64 points, 30 low-voltage faces; 2.568303 and 2.568183 cm² as documented |
| R client over HTTP (`tests/r/verify_http_areas.py`) | 18 cases, 54 interval areas, largest difference from the service 0 |
| MATLAB toolbox built and tested (`publication/native_clients/run_matlab_tests.m`) | 12 of 12 tests passed |
| OpenEP `getLowVoltageArea` on the two synthetic maps (`native_openep.m`) | largest difference from the service 4.4 × 10⁻¹⁶ cm² |
| Container image built from the `Dockerfile`, started with `docker compose` | services healthy; the image reports version 0.7.1; 60 of 60 requests answered with status 200; areas as above |
| `pulse-ep-create-user --password-stdin` with the password piped from PowerShell | account created, login succeeded |

The skipped tests include the two that read `/proc` (skipped on every platform
other than Linux) and one that needs the right to create symbolic links, which a
standard Windows account does not have.

Not checked on this workstation: the ParaView plugin (the installed ParaView
package needs Microsoft MPI, which was absent, and did not start), the clinical
exports, and the benchmark.

A first run on the same workstation with release 0.7.0 found the defects that
0.7.1 corrects (see the changelog): output containing characters outside the
console encoding stopped a command when the output was redirected, and a
password piped from PowerShell kept its carriage return.
