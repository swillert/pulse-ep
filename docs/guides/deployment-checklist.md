# Deployment security checklist

For whoever puts a pulse-ep service where more than one person can reach it.
Each item says what to set or do, how to check it, and what the software does
**not** do for you. The statements describe release 0.7.4 as its code behaves;
where a protection is absent, the item says so.

In the commands, `$URL` is the address users will type, and `$TOKEN` is an
access token:

```bash
TOKEN=$(curl -s -X POST "$URL/login_user" -H 'Content-Type: application/json' \
  -d '{"username":"<account>","password":"<password>"}' \
  | python -c 'import sys, json; print(json.load(sys.stdin)["access_token"])')
```

## 1. Before the first import: what the data contains

- [ ] **De-identify exports before importing them, to the degree your approval
  requires.** pulse-ep imports what the export contains. It does not remove,
  replace or flag identifiers.

    What is stored from an export:

    | Stored | Content |
    | --- | --- |
    | `studies.name` | CARTO: a component of the export's directory path joined with the study name in the catalogue. EnSite X: the study GUID of the export. |
    | `studies.provenance` | EnSite X: study GUID and console software version. |
    | `epmaps.map_name` | The map name the operator typed. |
    | `epmaps.mesh_file` | The mesh file name, where the import path records it. |
    | Points | The vendor's point ids, the tags on each point, annotation times and the acquisition-clock value of each signal window (`annotations.start_time`). |
    | Markers | Labels and attributes of ablation and landmark markers. |
    | Signals | Channel names, filter settings and segment labels in the database; the samples as Parquet files under `<study name>/…` in the waveform store. |
    | `import_jobs` | The server path of every export that was queued and its plan, which lists the file names inside the export. |

    Dates of birth, patient names and patient numbers are not read into
    fields of their own. They reach the database when they are part of a
    directory name, a study name, a map name or a label.

    *Check:* after a test import, read back what would be exposed —
    `select name, provenance from studies;`,
    `select distinct map_name from epmaps;`,
    `select source_path from import_jobs;` — and list the waveform store.

    *Not done for you:* no detection of identifying text, no pseudonymisation
    at import, no warning in the import review.

## 2. Transport and network

- [ ] **Terminate TLS in front of the service.** pulse-ep serves plain HTTP.
  Passwords are sent to `/login_user` in the request body and every later
  request carries the access token in the `Authorization` header; both are
  readable on the network without TLS. Run a reverse proxy (nginx, Caddy,
  Traefik) on the same host and forward to `127.0.0.1:5000`.

    *Check:* `curl -sI "$URL/login"` succeeds over `https://`; port 5000 is not
    reachable from another machine.

    *Not done for you:* no TLS, no HSTS or other security headers, no request
    rate limit.

- [ ] **Publish only the port users need.** `pulse-ep-server` binds
  `127.0.0.1` unless `PULSE_EP_HOST` says otherwise. The Docker image binds
  `0.0.0.0` inside the container, and `compose.yaml` publishes three ports on
  all interfaces of the host: the service (5000), PostgreSQL (5432) and, with
  the `admin` profile, pgAdmin (8080). Close them with the host firewall, or
  give the port variables an address (`POSTGRES_PORT=127.0.0.1:5432`,
  `PULSE_EP_HOST_PORT=127.0.0.1:5000`, `PGADMIN_PORT=127.0.0.1:8080`).

    *Check:* from another machine, `nc -vz <host> 5432`, `5000` and `8080` are
    refused.

- [ ] **Leave debug mode off and name the allowed origins.** `PULSE_EP_DEBUG`
  is off by default; switched on, `pulse-ep-server` runs Flask in debug mode,
  with its interactive debugger, which must not be reachable by anyone else.
  `PULSE_EP_CORS_ORIGINS` defaults to `*`; set it to the address of your own
  front end.

    *Check:* `grep -E 'PULSE_EP_(DEBUG|CORS_ORIGINS)' .env`.

## 3. Signing key

- [ ] **Set one generated `PULSE_EP_JWT_SECRET_KEY` for all server
  processes.** `pulse-ep-init` writes one into `.env` (mode 600; on Windows
  access for the current account only). By hand:
  `python -c "import secrets; print(secrets.token_urlsafe(48))"`.

    What the software does: under gunicorn — the server of the Docker image —
    the application refuses to load when the key is missing, empty or one of
    the example values that earlier documentation showed; gunicorn exits with
    `Worker failed to boot` and the reason is in the log. The same check
    applies under uWSGI and mod_wsgi, and under waitress, the server documented
    for Windows. It has been run under gunicorn and waitress.
    The single-process development server `pulse-ep-server` starts without a
    key, warns, and signs with a random key that ends at its restart.

    *Check:* twenty requests with one token all succeed —

    ```bash
    for i in $(seq 20); do
      curl -s -o /dev/null -w '%{http_code}\n' -H "Authorization: Bearer $TOKEN" "$URL/list_studies"
    done | sort | uniq -c        # expected: 20 200
    ```

    A mixture of `200` and `422` means the processes do not share a key.

    *Not done for you:* the key is not rotated, and it is not stored anywhere
    but where you put it. Whoever can read it can issue a token for any
    account and role. Changing it and restarting every process invalidates all
    issued tokens at once.

## 4. Accounts

- [ ] **Keep self-registration off.** It is off unless
  `PULSE_EP_ALLOW_SELF_REGISTRATION` is `1`, `true`, `yes` or `on`. With it
  on, anyone who reaches the service can create a `user` account, which reads
  and writes every study.

    *Check:*

    ```bash
    curl -s -o /dev/null -w '%{http_code}\n' -X POST "$URL/register_user" \
      -H 'Content-Type: application/json' -d '{"username":"probe","password":"probe"}'
    # expected: 401
    ```

- [ ] **Create accounts as an administrator, with the role stated.**
  `pulse-ep-init` creates the first administrator and prints a generated
  password once. Afterwards use
  `pulse-ep-create-user --username <name> --role user|readonly|admin`; the
  command's default role is `admin`, and it **updates** an account that
  already exists, role included. An administrator's token can also create
  accounts through `POST /register_user`.

    *Check:* `select username, role from users order by role;` — every
    `admin` is a person you can name.

    *Not done for you:* no password rules (any non-empty string is accepted),
    no lockout or delay after failed logins, no second factor, no SSO, LDAP
    or OIDC, no account expiry and no "disabled" flag.

- [ ] **Know how access ends.** An access token is valid for 15 minutes (the
  Flask-JWT-Extended default, which pulse-ep does not change) and cannot be
  revoked individually. It carries the role it was issued with: deleting an
  account, changing its password or lowering its role takes effect for new
  logins, and within 15 minutes for tokens already issued. To end all
  sessions immediately, change the signing key and restart.

    The browser front end keeps the token in the page's `localStorage`.

- [ ] **Roles are global. Separate what must be separate by deployment.**
  The three roles decide what an account may *do* — `readonly` reads and
  computes, `user` also imports and writes reports, `admin` also manages
  colormaps, map attributes and accounts. No role restricts *which* studies an
  account sees: every account, `readonly` included, can list and read every
  study, map, point and signal in the database, and can list the import jobs
  with their server paths and plans.

    *Check:* log in as the least privileged account you issue and call
    `GET /list_studies`. What it returns is what that person can read.

    *Not done for you:* no per-study, per-project or per-user access lists.
    Where two groups must not see each other's studies, run two deployments
    with two databases.

- [ ] **Treat the `user` role as able to read server-side files that are
  mapping exports.** `POST /api/import-jobs` takes a path on the server and is
  open to `user` and `admin`; the path is not confined to
  `PULSE_EP_DROP_DIR`. Run the service under an operating-system account that
  can read only the drop directory, the waveform store and the reports
  directory.

## 5. Database, files and backups

- [ ] **Replace the development credentials.** `compose.yaml` defaults to
  the PostgreSQL user, password and database `pulse`, and to the pgAdmin login
  `admin@example.com` / `admin` with pgAdmin's master password switched off.
  Set `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `PGADMIN_EMAIL` and
  `PGADMIN_PASSWORD` in `.env`, or do not start the `admin` profile.
  `PULSE_EP_DATABASE_URL` contains the password: keep `.env` at mode 600 and
  out of version control, or pass the password alone as
  `PULSE_EP_DATABASE_PASSWORD` from a secret store.

    *Check:* `psql "postgresql://pulse:pulse@<host>:5432/pulse" -c 'select 1'`
    fails; `stat -c %a .env` prints `600`.

- [ ] **Back up three things together:** the PostgreSQL database
  (`pg_dump`), the waveform store (`PULSE_EP_WAVEFORM_STORE_DIR`; the database
  holds only references to its Parquet files) and the configuration with the
  signing key. Generated reports (`PULSE_EP_REPORTS_DIR`) can be produced
  again from the database.

    *Check:* restore into an empty database and a copy of the store, start a
    service on it and download one signal.

    *Not done for you:* no backup, no encryption at rest — use the facilities
    of PostgreSQL and of the file system. `docker compose down -v` deletes the
    volumes, and `pulse-ep-import-carto --clear` drops every table, accounts
    included.

- [ ] **Apply migrations with each upgrade** (`pulse-ep-migrate`; the Docker
  image runs it before it starts), after a backup, and install a release by
  its tag rather than a moving branch.

## 6. Logs

- [ ] **Record access at the reverse proxy.** pulse-ep keeps no audit trail.

    What exists: diagnostic lines on standard output — for example the map id
    and field of a mesh request, the attribute filters and values of attribute
    requests, report ids and file paths, and, during an import, the importer's
    progress, which includes study and map names. None of these lines names
    the account. The development server also writes one line per request
    (method, path with query string, status). The gunicorn command of the
    Docker image does not enable an access log.

    What does not exist: a record of logins, of failed logins, of which
    account read or downloaded which study, or of account changes.

    *Check:* the proxy log shows a line for a request you just made, with a
    timestamp and the client address. To recognise requests from an MCP
    server, log the request header `X-Pulse-EP-Client`; its value starts with
    `pulse-ep-mcp`.

- [ ] **Treat the server log as containing study and map names**, and store
  and rotate it accordingly.

## 7. MCP (access for an AI client)

- [ ] **Leave it off unless you have established that study data may go to
  the model you connect.** `PULSE_EP_MCP_ENABLED` is off by default and on
  only for `1`, `true`, `yes` or `on`. While it is off the service answers
  403 to every request that identifies itself as the MCP server.
  `pulse-ep-mcp` reads the same variable from its own environment and serves
  no tools without it.

    *Check:*

    ```bash
    curl -s -o /dev/null -w '%{http_code}\n' -H 'X-Pulse-EP-Client: pulse-ep-mcp' \
      -H "Authorization: Bearer $TOKEN" "$URL/list_studies"      # expected: 403
    ```

    *Not done for you:* this is a switch for a client that names itself, not
    an access boundary. An account's credentials work with any other HTTP
    client, whatever the switch says.

- [ ] **If you turn it on, know what leaves the machine.** The MCP server is
  a separate process, normally on a user's workstation. Each tool reply goes
  to the MCP client and from there to the language model and its provider:
  map names, quantities, units, values, point measurements with their tags
  and annotation times, signal statistics and samples, and map attributes.
  Files written by the `fetch_*` tools stay in `PULSE_EP_MCP_DOWNLOAD_DIR` on
  that workstation until the client or the user uploads them.

- [ ] **Know what the anonymiser covers.** It is on by default
  (`PULSE_EP_MCP_ANONYMIZE`, `--no-anonymize`), and only whoever starts the
  MCP server can switch it; no tool can.

    | Passes the anonymiser | Does not |
    | --- | --- |
    | Every tool reply: the study name becomes `study/<id>`, also inside other strings; paths and the fields `operator`, `notes`, `comment(s)`, `patient*`, `date_of_birth`, `dob`, `mesh_file`, `data_uri`, `file`, `filename`, `source_path` become `[redacted]` | Map names, labels and tags, attribute values under other keys, the vendor's point ids, annotation and acquisition times, all measured values |
    | The JSON file written by `fetch_map` | The CSV written by `fetch_points` (point ids, tags, annotation times) and the Parquet file written by `fetch_waveform` (the stored file with its metadata) |

    A reply states what was redacted: `anonymized` is `true` only when the
    reply and any file it points to passed the anonymiser. The replies of
    `fetch_points` and `fetch_waveform` therefore carry `"anonymized": false`
    with `"reply_anonymized": true` and `"file_anonymized": false`.

    *Not done for you:* the anonymiser is a guard against handing over a study
    name by accident. It does not make a data set anonymous in the sense of
    data-protection law, and it does not inspect free text for names.

- [ ] **Give the MCP server a `readonly` account of its own**
  (`pulse-ep-init --mcp --mcp-user <name>`). It can still read every study of
  the deployment; where the model may see only some studies, serve those from
  a separate deployment.

## See also

- [Configuration](../getting-started/configuration.md) — every setting.
- [Managing users](managing-users.md) — roles and account commands.
- [Docker deployment](docker-deployment.md) — volumes, upgrades, backups.
- [The MCP server](mcp.md) — tools, settings and the redaction rules in full.
