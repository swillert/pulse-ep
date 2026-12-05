# Installation

Python 3.10 or newer is required. PostgreSQL is needed for persistent storage
and the shared service; in-memory readers and the synthetic demo need no
running database. The supplied deployment and publication checks use
PostgreSQL 16. The CI test matrix covers CPython 3.10 through 3.14.

## From a release

pulse-ep is installed from source. Releases are tags of the public
repository and are archived on Zenodo (concept DOI
[10.5281/zenodo.20263542](https://doi.org/10.5281/zenodo.20263542)); there is
no package on PyPI. To install release 0.7.4:

```bash
git clone --branch v0.7.4 https://github.com/swillert/pulse-ep.git
cd pulse-ep
python -m venv .venv
source .venv/bin/activate
pip install -e ".[all]"
```

A source archive of the release, from Zenodo or from the tag on GitHub, is
installed the same way from the directory that contains `pyproject.toml`.
Without `--branch`, the clone is the development state of `main`.

These activation commands are for a POSIX shell. On Windows, activate the
virtual environment with `.venv\Scripts\Activate.ps1` in PowerShell. Where
PowerShell refuses to run scripts (the default execution policy of a Windows
client), use `.venv\Scripts\activate.bat` in `cmd`, or skip the activation and
call `.venv\Scripts\python.exe` and the commands in `.venv\Scripts\` directly.
gunicorn does not run on Windows. The `server` extra installs
[waitress](https://docs.pylonsproject.org/projects/waitress/) there instead;
start the service with
`python -m waitress --listen=127.0.0.1:5000 --threads=8 pulse_ep.server.app:app`.
Like gunicorn, it does not start without a configured signing key. Windows has
no file modes: `pulse-ep-init` restricts the settings file to the current
account with an access-control entry (`icacls`).
An editable installation picks up changes in the checkout immediately.
For a fixed installation, omit `-e` and install from the chosen release checkout.

## Optional dependencies

The base package includes the numerical, mesh, plotting, database and Parquet
libraries, including PyVista and VTK. Extras add these capabilities:

| Extra | Adds | Use |
| --- | --- | --- |
| `server` | Flask, JWT, CORS, bcrypt, gunicorn (waitress on Windows) | REST service and browser viewer |
| `figures` | reportlab, openpyxl, simplekml | PDF, Excel and KML report generators |
| `sevenzip` | py7zr | 7-Zip archives, including CARTO files named `.zip` |
| `mcp` | MCP SDK | MCP stdio server and protocol example |
| `dev` | pytest, pytest-cov, ruff, mypy | Tests and code checks |
| `docs` | MkDocs Material, mkdocstrings and Markdown plugins | Documentation site |
| `all` | All six extras above | Full development installation |

For example, `pip install -e ".[server,figures,sevenzip]"` installs a service
with report generation and support for both ZIP and 7-Zip exports.
JupyterLab and R, MATLAB or ParaView are installed separately when using the
corresponding [client examples](../examples/index.md).

## Verify the installation

From the activated environment and repository root:

```bash
pulse-ep-demo
python -c "import pulse_ep; print(pulse_ep.__version__)"
examples/verify.sh
```

The demo prints an in-memory synthetic mesh summary. The verification script
parses the paired synthetic CARTO and EnSite X exports without a database.
With `[all]` installed, run the complete local test suite:

```bash
pytest -q
ruff check .
ruff format --check .
```

The suite needs no live database. Tests for optional components require
the corresponding extras; with the complete installation they run rather than
skip, with one exception: the end-to-end example on PostgreSQL
(`tests/test_synthetic_collection_example.py`) runs only when
`PULSE_EP_TEST_DATABASE_URL` names a server on which the account may create
a database:

```bash
PULSE_EP_TEST_DATABASE_URL=postgresql://pulse:pulse@localhost:5432/postgres \
  pytest -q tests/test_synthetic_collection_example.py
```

## With Docker

The repository includes PostgreSQL and an optional server container:

```bash
cp .env.example .env
# Set PULSE_EP_JWT_SECRET_KEY and the database credentials in .env.
# The server container does not start without the key.
docker compose --profile server up -d --build
docker compose exec server pulse-ep-migrate
docker compose exec server pulse-ep-populate-colormaps
docker compose exec server pulse-ep-create-user --username admin --role admin
```

Docker Compose 2.24 or newer is required by the `env_file.required` option.
See [Docker deployment](../guides/docker-deployment.md) for persistent signal
storage, importing and upgrades. With this route, run commands inside the
server container, for example `docker compose exec server pulse-ep-demo`.

## Next steps

- [Quickstart](quickstart.md): configure, import and inspect a study.
- [Configuration](configuration.md): settings and their precedence.
- [Examples](../examples/index.md): connect analysis environments.
