import os
import re
import secrets
import sys
import threading
import warnings

import numpy as np
from flask import Flask, jsonify, redirect, render_template, request, send_file, url_for
from flask import json as flask_json
from flask_bcrypt import Bcrypt
from flask_cors import CORS
from flask_jwt_extended import (
    JWTManager,
    create_access_token,
    get_jwt,
    jwt_required,
    verify_jwt_in_request,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.attributes import flag_modified

from pulse_ep.core.config import JWT_KEY_PLACEHOLDERS, get_settings
from pulse_ep.core.database import get_db_session
from pulse_ep.core.epmap import EPMap
from pulse_ep.core.models import (
    AttributeMetadata,
    ColormapModel,
    EPMapAttributes,
    EPMapModel,
    ReportModel,
    StudyModel,
    UserModel,
)
from pulse_ep.core.scalar_field import default_unit, valid_values
from pulse_ep.core.surface_area import AREA_METHODS, checked_distance
from pulse_ep.server.roles import ADMIN, ROLES, USER, admin_only, writes

_settings = get_settings()

REPORTS_DIR = _settings.reports_dir
os.makedirs(REPORTS_DIR, exist_ok=True)


def _multiprocess_runner() -> str | None:
    """Name the production WSGI server this process belongs to, if any.

    gunicorn's arbiter sets ``SERVER_SOFTWARE`` before it loads the application
    (also with ``--preload``); uWSGI and mod_wsgi place a module of their own
    name into the interpreter they embed. Each of them can serve one
    application from several processes, start additional ones and replace
    them, so a key that exists only in one process is never safe there.
    waitress, the server documented for Windows, serves from one process; it
    has imported its own package before it loads the application. A key that
    ends with that process would end every session at each restart, so the
    same rule applies.
    """
    if os.environ.get("SERVER_SOFTWARE", "").startswith("gunicorn"):
        return "gunicorn"
    for module in ("uwsgi", "mod_wsgi", "waitress"):
        if module in sys.modules:
            return module
    return None


def _signing_key(configured: str | None) -> str:
    """The configured JWT key, or a temporary one for a single-process server.

    Without a configured key (missing, empty or one of the published example
    values) every process would sign with a random key of its own. For the
    development server of ``pulse-ep-server`` that only means tokens end at a
    restart. Behind a multi-process WSGI server it means that a token issued
    by one worker is rejected by the next, so the application refuses to load
    there: the server does not start instead of failing intermittently.
    """
    if configured and configured not in JWT_KEY_PLACEHOLDERS:
        return configured
    runner = _multiprocess_runner()
    if runner is not None:
        raise RuntimeError(
            f"PULSE_EP_JWT_SECRET_KEY is not set (or is a published example value) and this "
            f"process is served by {runner}. "
            + (
                "Access tokens would be signed with a key that ends with this process, so "
                "every restart would end all sessions. "
                if runner == "waitress"
                else "Each worker would sign access tokens with a key of its own and reject "
                "the tokens of the others. "
            )
            + "Run pulse-ep-init, or set the variable to a generated value for every worker: "
            'python -c "import secrets; print(secrets.token_urlsafe(48))"'
        )
    warnings.warn(
        "Using a temporary process-local JWT signing key. Configure "
        "PULSE_EP_JWT_SECRET_KEY with a generated secret for a shared deployment.",
        RuntimeWarning,
        stacklevel=2,
    )
    return secrets.token_urlsafe(48)


app = Flask(__name__)
app.config["JWT_SECRET_KEY"] = _signing_key(_settings.resolved_jwt_secret_key)
app.config["BCRYPT_LOG_ROUNDS"] = _settings.bcrypt_log_rounds
jwt = JWTManager(app)
bcrypt = Bcrypt(app)
CORS(app, origins=_settings.cors_origins)

# Import-queue REST API (list / inspect / edit-plan / prepare / commit jobs).
from pulse_ep.server.import_api import import_api  # noqa: E402

app.register_blueprint(import_api)

# Map comparison REST API (delta field between two maps).
from pulse_ep.server.compare_api import compare_api  # noqa: E402

app.register_blueprint(compare_api)


#: How the MCP server identifies itself on every request. Sent so a deployment
#: can see AI access in its logs, and refuse it when it does not want it.
MCP_CLIENT_HEADER = "X-Pulse-EP-Client"
MCP_CLIENT_NAME = "pulse-ep-mcp"


@app.before_request
def _gate_mcp_access():
    """Refuse MCP requests where the deployment has switched them off.

    A deployment decides whether it is reachable by an AI client at all —
    ``PULSE_EP_MCP_ENABLED=1``, refused while unset — rather than that
    decision living only in whoever starts the MCP server. It is opt-in
    because serving it means study data leaves here for a language model.

    This is a gate, not a boundary: the MCP names itself honestly, and
    anything it can do a user with the same credentials can do with ``curl``.
    It stops a forgotten, inherited or misconfigured MCP — which is the case
    that actually happens. What stops a person is the account: do not issue
    one, or disable it.
    """
    client = (request.headers.get(MCP_CLIENT_HEADER) or "").strip()
    if client.startswith(MCP_CLIENT_NAME) and not get_settings().mcp_enabled:
        return (
            jsonify(
                {
                    "error": "MCP access is disabled on this deployment",
                    "hint": "set PULSE_EP_MCP_ENABLED=1 on the server to allow it",
                }
            ),
            403,
        )
    return None


@app.route("/")
def index():
    return redirect(url_for("login"))


@app.route("/login")
def login():
    return render_template(
        "login.html", allow_self_registration=get_settings().allow_self_registration
    )


@app.route("/register")
def register():
    if not get_settings().allow_self_registration:
        return redirect(url_for("login"))
    return render_template("register.html")


@app.route("/dashboard")
def dashboard():
    return render_template("dashboard.html")


@app.route("/import")
def import_review():
    return render_template("import.html")


@app.route("/register_user", methods=["POST"])
def register_user():
    """Create a standard account by self-registration or provision any role as an administrator."""
    allow_self_registration = get_settings().allow_self_registration
    verify_jwt_in_request(optional=allow_self_registration)
    caller = get_jwt().get("role")
    if not allow_self_registration and caller != ADMIN:
        return jsonify({"msg": "Only an administrator may create an account"}), 403

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"msg": "A JSON object is required"}), 400
    username = data.get("username")
    password = data.get("password")
    if (
        not isinstance(username, str)
        or not isinstance(password, str)
        or not username
        or not password
    ):
        return jsonify({"msg": "Non-empty username and password strings are required"}), 400
    role = data.get("role", USER)
    if not isinstance(role, str) or not role:
        return jsonify({"msg": "A role string is required"}), 400

    if role != USER and caller != ADMIN:
        return jsonify({"msg": "Only an administrator may create a privileged account"}), 403
    if role not in ROLES:
        return jsonify({"msg": f"Unknown role {role!r}; one of {list(ROLES)}"}), 400

    hashed_password = bcrypt.generate_password_hash(password).decode("utf-8")
    try:
        with get_db_session() as session:
            user = UserModel(username=username, password=hashed_password, role=role)
            session.add(user)
            session.commit()
    except IntegrityError:
        return jsonify({"msg": "Username already exists"}), 400

    return jsonify({"msg": "User registered successfully"}), 201


@app.route("/login_user", methods=["POST"])
def login_user():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"msg": "A JSON object is required"}), 400
    username = data.get("username")
    password = data.get("password")
    if (
        not isinstance(username, str)
        or not isinstance(password, str)
        or not username
        or not password
    ):
        return jsonify({"msg": "Non-empty username and password strings are required"}), 400
    with get_db_session() as session:
        user = session.query(UserModel).filter_by(username=username).first()
        if user and bcrypt.check_password_hash(user.password, password):
            access_token = create_access_token(
                identity=username, additional_claims={"role": user.role}
            )
            return jsonify(access_token=access_token), 200
        else:
            return jsonify({"msg": "Bad username or password"}), 401


@app.route("/list_studies", methods=["GET"])
@jwt_required()
def list_studies():
    with get_db_session() as session:
        studies = StudyModel.get_study_list(session)
        studies_serializable = [
            {"id": study[0], "study_name": study[1], "vendor": study[2]} for study in studies
        ]
    return jsonify(studies_serializable)


@app.route("/list_epmaps_in_study/<int:study_id>", methods=["GET"])
@jwt_required()
def list_epmaps_in_study(study_id):
    with get_db_session() as session:
        epmaps = StudyModel.get_epmap_list_by_id(session, study_id)
        if epmaps is None:
            return jsonify({"error": "Study not found"}), 404

        epmaps_serializable = [
            {
                "id": epmap[0],
                "study_id": study_id,
                "map_name": epmap[1],
                # the vendor's own count, null where it reports none …
                "number_of_points": epmap[2],
                # … and what is actually stored, which is what a client needs
                # to decide whether a map has anything to plot.
                "measurement_points": epmap[3],
            }
            for epmap in epmaps
        ]
    return jsonify(epmaps_serializable)


def _scalar_range(values, status_mask=None) -> dict:
    """``{"min": …, "max": …, "n_valid": …}`` for a stored scalar field.

    Exports mark absent measurements as NaN, so the range must ignore them;
    a field that is entirely NaN reports nulls rather than failing. A vertex
    the vendor's status marks invalid is absent in the same way
    (:func:`pulse_ep.core.scalar_field.valid_values`): an EnSite X vertex
    beyond the interpolation distance carries a number, and counting it made
    ``n_valid`` the vertex count of the mesh. A mask that does not match the
    values in length says nothing about any vertex, so nothing is valid.
    """
    if values is None:
        return {"min": None, "max": None, "n_valid": 0}
    try:
        arr = np.asarray(valid_values(np.asarray(values, dtype=float), status_mask), dtype=float)
    except ValueError:
        return {"min": None, "max": None, "n_valid": 0}
    finite = arr[np.isfinite(arr)]
    if finite.size == 0:
        return {"min": None, "max": None, "n_valid": 0}
    return {"min": float(finite.min()), "max": float(finite.max()), "n_valid": int(finite.size)}


def _status_invalid(status_mask) -> int | None:
    """Vertices a stored field's status mask marks invalid; ``None`` without a mask."""
    if status_mask is None:
        return None
    mask = np.asarray(status_mask, dtype=bool)
    return int(mask.size - np.count_nonzero(mask))


@app.route("/epmaps/<int:map_id>/scalars", methods=["GET"])
@jwt_required()
def list_map_scalars(map_id):
    """The quantities this map actually carries.

    The viewer used to offer a fixed ACT / VOL dropdown — CARTO's field names —
    so an EnSite X map could not be displayed at all. Clients read the choices
    from here instead, and each entry carries its ``kind`` and unit for
    labelling and colour scaling.
    """
    with get_db_session() as session:
        epmap_model = EPMapModel.retrieve(session, map_id)
        if not epmap_model:
            return jsonify({"error": f"EPMap {map_id} not found"}), 404
        fields = epmap_model.scalar_fields or {}

    primary = None
    for kind in EPMap.PRIMARY_SCALAR_ORDER:
        if kind in fields:
            primary = kind
            break
    scalars = [
        {
            "name": name,
            "kind": f.get("kind"),
            "unit": f.get("unit") or default_unit(f.get("kind", "")),
            "source": f.get("source"),
            # "declared" / "inferred" for the CARTO LAT slot, whose quantity
            # the export does not state; null where the export names it and on
            # fields stored before 0.7.0.
            "kind_basis": f.get("kind_basis"),
            # The range over the stored field, so a client can choose
            # sensible intervals or colour limits. Without it the example
            # clients had to assume one, and the pace-mapping default
            # (50-100 %) reported zero area for every voltage map in mV.
            # Note this is the stored mesh; /get_mesh_data serves a repaired,
            # smaller one, so its range can be marginally narrower.
            **_scalar_range(f.get("values"), f.get("status_mask")),
            # How many vertices the vendor's status excludes from the three
            # numbers above; null where the export carries no status (CARTO).
            "n_status_invalid": _status_invalid(f.get("status_mask")),
        }
        for name, f in fields.items()
    ]
    return jsonify(
        {
            "map_id": map_id,
            "primary": primary or (scalars[0]["name"] if scalars else None),
            "scalars": scalars,
        }
    )


@app.route("/epmaps/<int:map_id>/openep", methods=["GET"])
@jwt_required()
def map_as_openep(map_id):
    """This map as OpenEP's ``userdata``, so MATLAB needs no file handed to it.

    ``pulse-ep-export-openep`` writes the same structure to a ``.mat``, which
    suits a bulk export on the machine holding the database. A MATLAB session
    on someone's laptop should not need that, nor a database credential: it is
    a client of this API like the viewer and the example scripts, and this is
    the endpoint it reads.

    Arrays come back as nested lists, since JSON has no other shape for them —
    ``examples/matlab/pe_to_openep.m`` turns them back into matrices and builds
    the ``triangulation`` object. ``notes`` says what the structure could not
    carry; it is part of the answer and not a side channel.
    """
    from pulse_ep.core.openep_io import stored_userdata

    with get_db_session() as session:
        epmap_model = EPMapModel.retrieve(session, map_id)
        if not epmap_model:
            return jsonify({"error": f"EPMap {map_id} not found"}), 404
        include_points = request.args.get("include_points", "1").strip().lower() not in {
            "0",
            "false",
            "no",
        }
        try:
            scale = request.args.get("signal_scale_to_mv")
            ids = request.args.get("ablation_ids", "")
            ecg = request.args.get("ecg_channels")
            userdata = stored_userdata(
                session,
                epmap_model,
                include_points=include_points,
                include_signals=request.args.get("include_signals", "0").lower()
                in {"1", "true", "yes"},
                ablation_scope=request.args.get("ablation_scope", "none"),
                ablation_ids=[int(x) for x in ids.split(",")] if ids else None,
                signal_scale_to_mv=float(scale) if scale is not None else None,
                ecg_channels=ecg.split(",") if ecg is not None else None,
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
    return jsonify(_jsonable(userdata))


def _jsonable(value):
    """Arrays to nested lists, non-finite floats to ``null``.

    NaN is not JSON, and an empty OpenEP slot is exactly what NaN means here —
    a quantity this map never measured. ``null`` says the same thing in a form
    every client can read; MATLAB turns it back into NaN.
    """
    import math

    if isinstance(value, np.ndarray):
        return _jsonable(value.tolist())
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (np.floating, float)):
        return None if not math.isfinite(float(value)) else float(value)
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    return value


@app.route("/epmaps/<int:map_id>/points", methods=["GET"])
@jwt_required()
def list_map_points(map_id):
    """The acquisition points behind a map, paged.

    The whole point set was only reachable through
    ``/get_mesh_data?representation=raw``, which returns the mesh alongside —
    tens of thousands of vertices to read a few hundred measurements. This is
    the point set on its own, with ``measurements`` flattened to
    ``{name: value}`` and the units stated once for the page.

    ``limit=0`` returns every point: a map holds hundreds to a few thousand,
    which is a reasonable single response, and a client that wants them all
    should not have to page for them.
    """
    from pulse_ep.core.models import MeasurementPointModel

    try:
        limit = int(request.args.get("limit", 500))
        offset = int(request.args.get("offset", 0))
    except ValueError:
        return jsonify({"error": "limit and offset must be integers"}), 400

    with get_db_session() as session:
        epmap_model = EPMapModel.retrieve(session, map_id)
        if not epmap_model:
            return jsonify({"error": f"EPMap {map_id} not found"}), 404
        query = (
            session.query(MeasurementPointModel)
            .filter_by(map_id=map_id)
            .order_by(MeasurementPointModel.point_index)
        )
        count = query.count()
        rows = query.offset(offset).limit(limit if limit > 0 else None).all()

        units, points = {}, []
        for row in rows:
            measurements = row.measurements or {}
            for name, entry in measurements.items():
                units.setdefault(name, entry.get("unit", ""))
            points.append(
                {
                    "point_index": row.point_index,
                    "source_id": row.source_id,
                    "position": row.position,
                    "measurements": {n: e.get("value") for n, e in measurements.items()},
                    "tags": row.tags or [],
                    # where this point's beat sits in the signal recorded for
                    # it — the components its activation time was derived from
                    "annotations": row.annotations or {},
                }
            )
    return jsonify(
        {
            "map_id": map_id,
            "count": count,
            "offset": offset,
            "returned": len(points),
            "units": units,
            "points": points,
        }
    )


@app.route("/epmaps/<int:map_id>/waveforms", methods=["GET"])
@jwt_required()
def list_map_waveforms(map_id):
    """The signal windows recorded for this map, without their samples.

    Listing them was only possible through ``/get_mesh_data?representation=raw``,
    which drags a whole mesh along — tens of thousands of vertices to answer
    "which signals are there". The samples themselves stay behind
    ``/waveforms/<id>/download``.

    CARTO records one window per acquisition and a multi-electrode catheter
    takes several points from it, so rows can share a ``data_uri``; each row
    is one point's view of that window.
    """
    from pulse_ep.core.models import WaveformModel

    with get_db_session() as session:
        epmap_model = EPMapModel.retrieve(session, map_id)
        if not epmap_model:
            return jsonify({"error": f"EPMap {map_id} not found"}), 404
        rows = (
            session.query(WaveformModel)
            .filter(
                (WaveformModel.map_id == map_id)
                | (
                    (WaveformModel.study_id == epmap_model.study_id)
                    & WaveformModel.map_id.is_(None)
                )
            )
            .order_by(WaveformModel.id)
            .all()
        )
        waveforms = [
            {
                "id": row.id,
                "study_id": row.study_id,
                "map_id": row.map_id,
                "point_source_id": row.point_source_id,
                "signal_type": row.signal_type,
                "sample_rate": row.sample_rate,
                "n_samples": row.n_samples,
                "n_channels": row.n_channels,
                "channels": row.channels,
                "segment": row.segment,
                "download_url": f"/waveforms/{row.id}/download",
            }
            for row in rows
        ]
    return jsonify({"map_id": map_id, "count": len(waveforms), "waveforms": waveforms})


def get_epmap_from_db(map_id, include_points=True):
    with get_db_session() as session:
        epmap_model = EPMapModel.retrieve(session, map_id)
        if not epmap_model:
            raise ValueError(f"EPMap with ID {map_id} not found in the database.")
        return epmap_model.to_epmap(include_points=include_points)


@app.route("/get_epmaps", methods=["POST"])
@jwt_required()
def get_epmaps_by_ids():
    """
    Endpoint to retrieve details of one or multiple EPMaps by their IDs.
    Expects a JSON payload with 'epmap_ids' as a list of EPMap IDs.
    """
    data = request.get_json()
    epmap_ids = data.get("epmap_ids", [])

    if not epmap_ids or not isinstance(epmap_ids, list):
        return jsonify({"msg": "A list of EPMap IDs is required."}), 400

    with get_db_session() as session:
        # Query for the specified EPMap IDs
        epmaps = (
            session.query(
                EPMapModel.id,
                EPMapModel.study_id,
                EPMapModel.study_name,
                EPMapModel.map_name,
                EPMapModel.number_of_points,
            )
            .filter(EPMapModel.id.in_(epmap_ids))
            .all()
        )

        # If no results found for given IDs, return a 404 response
        if not epmaps:
            return jsonify({"msg": "No EPMaps found for the given IDs."}), 404

        # Serialize the EPMaps data
        epmaps_serializable = [
            {
                "id": epmap.id,
                "study_id": epmap.study_id,
                "study_name": epmap.study_name,
                "map_name": epmap.map_name,
                "number_of_points": epmap.number_of_points,
            }
            for epmap in epmaps
        ]

    return jsonify(epmaps_serializable), 200


@app.route("/get_mesh_data", methods=["GET"])
@jwt_required()
def get_mesh_data():
    representation = request.args.get("representation", "display")
    if representation not in {"raw", "display"}:
        return jsonify({"error": "representation must be raw or display"}), 400
    if representation == "raw":
        from pulse_ep.server.raw_export import export_map

        try:
            map_id = int(request.args.get("map_id", ""))
        except ValueError:
            return jsonify({"error": "map_id must be an integer"}), 400
        with get_db_session() as session:
            model = EPMapModel.retrieve(session, map_id)
            if model is None:
                return jsonify({"error": "Map not found"}), 404
            try:
                data = export_map(
                    session,
                    model,
                    request.args.get("scalar_name") or None,
                    include=request.args.get("include"),
                )
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400
            return jsonify(data)

    print("Received request for /get_mesh_data")

    map_id = request.args.get("map_id")
    # No scalar named: let the map choose its own primary quantity, which
    # differs per vendor ("act" was CARTO-only and 404s every EnSite X map).
    scalar_name = request.args.get("scalar_name") or None

    print(f"Received map_id: {map_id}, scalar_name: {scalar_name}")

    try:
        distance_arg = request.args.get("distance", "5")
        distance = None if distance_arg == "none" else float(distance_arg)
        if distance is not None and (not np.isfinite(distance) or distance < 0):
            raise ValueError("invalid distance")
        print(f"Parsed distance: {distance}")
    except ValueError:
        return jsonify({"error": "Distance must be finite and nonnegative, or 'none'."}), 400

    try:
        map_id = int(map_id)
        print(f"Parsed map_id: {map_id}")
    except (TypeError, ValueError):
        print("Invalid map_id. It must be an integer.")
        return jsonify({"error": "Invalid map_id. It must be an integer."}), 400

    try:
        ep_map = get_epmap_from_db(map_id)
        print(f"Retrieved EPMap for map_id {map_id}")
    except ValueError as e:
        print(f"Error retrieving EPMap: {str(e)}")
        return jsonify({"error": str(e)}), 404

    try:
        # Extract the mesh data
        data = ep_map.extract_mesh_data(scalar_name=scalar_name, distance=distance)

        # Unwrap the dictionary into individual variables
        vertices = data["mesh_data"]["vertices"]
        faces = data["mesh_data"]["faces"]
        scalar_data = data["mesh_data"]["scalar_data"]
        normalized_scalar_data = data["mesh_data"]["normalized_scalar_data"]

        coordinates = data["point_data"]["coordinates"]
        point_scalar_data = data["point_data"]["scalar_data"]
        normalized_point_scalar_data = data["point_data"]["normalized_scalar_data"]

        # Additional validation of the unwrapped data
        if (
            vertices is None
            or faces is None
            or scalar_data is None
            or normalized_scalar_data is None
        ):
            raise KeyError("Missing mesh data in the extracted data.")

        if coordinates is None or point_scalar_data is None:
            raise KeyError("Missing point data in the extracted data.")

    except (ValueError, KeyError) as e:
        print(f"Error extracting mesh data: {str(e)}")
        return jsonify({"error": str(e)}), 400

    # Convert data to a JSON-compatible format
    try:
        mesh_data = {
            "vertices": vertices.tolist(),
            "faces": faces.tolist(),
            "scalar_data": scalar_data.tolist(),
            "normalized_scalar_data": normalized_scalar_data.tolist(),
        }
        print("Converted mesh data to JSON-compatible format.")

        point_data = {
            "coordinates": coordinates.tolist(),
            "scalar_data": point_scalar_data.tolist() if point_scalar_data is not None else None,
            "normalized_scalar_data": normalized_point_scalar_data.tolist()
            if normalized_point_scalar_data is not None
            else None,
        }
        print("Converted point data to JSON-compatible format.")
    except Exception as e:
        print(f"Error converting data to JSON-compatible format: {str(e)}")
        return jsonify({"error": "Error converting data to JSON-compatible format."}), 400

    # Echo the quantity that was used, so a client that omitted scalar_name
    # knows what it received.
    # A legacy name ("act", "vol") is echoed as asked; the unit is that of the
    # field it resolved to.
    resolved = ep_map.resolve_field(data.get("scalar_name"))
    response_data = {
        "scalar_name": data.get("scalar_name"),
        "scalar_unit": resolved[1].unit if resolved else "",
        "mesh_data": mesh_data,
        "point_data": point_data,
    }

    # Convert to JSON string and handle NaN
    try:
        json_raw = flask_json.dumps(response_data)
        json_raw = re.sub(r"\bNaN\b", "null", json_raw)
        print("Converted response data to JSON string.")
    except Exception as e:
        print(f"Error during JSON conversion: {str(e)}")
        return jsonify({"error": "Error during JSON conversion."}), 400

    print("Successfully processed /get_mesh_data request.")

    return app.response_class(response=json_raw, status=200, mimetype="application/json")


@app.route("/epmaps/filter_by_attributes", methods=["POST"])
@jwt_required()
def filter_epmaps_by_attributes():
    """
    Endpoint to filter EPMaps based on attributes stored in the `attributes` JSONB field and return matching map_ids.
    """
    data = request.get_json()
    filters = data.get("filters", {})  # Default to an empty dictionary if 'filters' is not provided

    print("Received filters:", filters)  # Debugging print

    if not isinstance(filters, dict):
        return jsonify({"msg": "Filters must be provided as a dictionary"}), 400

    with get_db_session() as session:
        query = session.query(EPMapAttributes)

        # If filters are empty, return all map_ids from EPMapModel (not EPMapAttributes,
        # which only has entries for maps that have had attributes set)
        if not filters:
            print("No filters provided, returning all map_ids.")
            map_ids = [row.id for row in session.query(EPMapModel.id).all()]
            return jsonify({"map_ids": map_ids}), 200

        # Convert filters into JSONB-compatible format
        def convert_value(value):
            if isinstance(value, str):
                if value.lower() == "true":
                    return True
                elif value.lower() == "false":
                    return False
            return value

        converted_filters = {k: convert_value(v) for k, v in filters.items()}
        print("Converted filters:", converted_filters)  # Debugging print

        # Apply filters for JSONB attributes using @> operator
        query = query.filter(
            EPMapAttributes.attributes.op("@>")(flask_json.dumps(converted_filters))
        )

        # Retrieve matching map IDs
        map_ids = [entry.map_id for entry in query.all()]
        print("Matching map IDs:", map_ids)  # Debugging print

    return jsonify({"map_ids": map_ids}), 200


@app.route("/epmaps/set_attributes", methods=["POST"])
@jwt_required()
@admin_only
def set_attributes_for_epmaps():
    """
    Endpoint to set or update a list of attributes for a given list of map_ids in EPMapAttributes.
    """
    data = request.get_json()
    map_ids = data.get("map_ids")
    attribute_values = data.get("attribute_values")

    print("Received data:", data)
    print("Map IDs:", map_ids)
    print("Attribute Values:", attribute_values)

    if not map_ids or not isinstance(map_ids, list):
        return jsonify({"msg": "A list of map_ids is required"}), 400
    if not attribute_values or not isinstance(attribute_values, dict):
        return jsonify({"msg": "Attribute values must be provided as a dictionary"}), 400

    with get_db_session() as session:
        for map_id in map_ids:
            entry = session.query(EPMapAttributes).filter_by(map_id=map_id).first()

            if entry is None:
                print(f"Creating new EPMapAttributes entry for map_id {map_id}")
                entry = EPMapAttributes(map_id=map_id)
                session.add(entry)

            # Set attributes
            for key, value in attribute_values.items():
                print(f"Setting attribute {key} to {value} for map_id {map_id}")

            entry.set_attributes(attribute_values)

        try:
            print("Attempting to commit session changes...")
            session.commit()
            print("Session committed successfully.")

            # Verify by re-querying for the first map_id
            test_id = map_ids[0]
            test_entry = session.query(EPMapAttributes).filter_by(map_id=test_id).first()
            print(
                f"Re-querying after commit for map_id {test_id}: {test_entry.attributes}"
            )  # Check if "a" is set to "sad"

        except Exception as e:
            print("Error during session commit:", e)
            session.rollback()
            return jsonify(
                {"msg": "Failed to commit changes to the database.", "error": str(e)}
            ), 500

    print("Attributes updated successfully.")
    return jsonify({"msg": "Attributes set or updated for the provided map_ids"}), 200


@app.route("/epmaps/get_attributes", methods=["POST"])
@jwt_required()
def get_attributes_for_epmaps():
    """
    Endpoint to retrieve a list of attributes and their values for a given map_id or a list of map_ids in EPMapAttributes.
    """
    data = request.get_json()
    map_ids = data.get("map_ids")
    attributes = data.get("attributes")

    if not map_ids or not isinstance(map_ids, list):
        return jsonify({"msg": "A list of map_ids is required"}), 400

    with get_db_session() as session:
        results = {}
        for map_id in map_ids:
            entry = session.query(EPMapAttributes).filter_by(map_id=map_id).first()
            if entry:
                entry_dict = entry.get_all_attributes()

                # Filter for specific attributes if requested
                if attributes:
                    entry_dict = {attr: entry_dict.get(attr) for attr in attributes}

                results[map_id] = entry_dict
            else:
                # If map_id does not exist, insert None
                results[map_id] = None

    return jsonify({"attributes": results}), 200


@app.route("/epmaps/distinct_attributes", methods=["GET"])
@jwt_required()
def get_distinct_attributes():
    """
    Endpoint to retrieve all distinct attribute names and types from the AttributeMetadata table.
    """
    try:
        with get_db_session() as session:
            # Fetch all attributes with their types from the AttributeMetadata table
            metadata_entries = session.query(
                AttributeMetadata.name, AttributeMetadata.data_type, AttributeMetadata.default_value
            ).all()
            distinct_attributes = [
                {"name": entry[0], "type": entry[1], "default_value": entry[1]}
                for entry in metadata_entries
            ]

        return jsonify({"distinct_attributes": distinct_attributes}), 200
    except Exception as e:
        print(f"Error retrieving distinct attributes: {e}")
        return jsonify({"error": "Failed to retrieve distinct attributes"}), 500


@app.route("/calculate_areas_for_intervals", methods=["POST"])
@jwt_required()
def calculate_areas_for_intervals_endpoint():
    data = request.get_json()

    if not isinstance(data, dict) or not data:
        return jsonify({"error": "No input data provided"}), 400

    map_id = data.get("map_id")
    scalar_name = data.get("scalar_name") or None
    intervals = data.get("intervals")
    method = data.get("method", "triangle_mean")
    if method not in ("triangle_mean", "piecewise_linear", "openep"):
        return jsonify({"error": "Unknown area method."}), 400
    try:
        distance = checked_distance(data.get("distance", None if method == "openep" else 5.0))
    except ValueError:
        return jsonify({"error": "Distance must be finite and nonnegative, or null."}), 400

    if not intervals:
        return jsonify({"error": "Intervals must be provided."}), 400

    try:
        map_id = int(map_id)
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid map_id. It must be an integer."}), 400

    try:
        ep_map = get_epmap_from_db(map_id)
    except ValueError as e:
        return jsonify({"error": str(e)}), 404

    # Ensure intervals are iterable pairs
    try:
        areas = ep_map.calculate_areas_for_intervals(
            intervals, scalar_name=scalar_name, distance=distance, method=method
        )
    except TypeError:
        return jsonify({"error": "Intervals should be pairs of min and max values."}), 400
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    # Convert areas to JSON-compatible format, replacing NaN with None
    areas = [None if np.isnan(area) else area for area in areas]

    # Say what the numbers are: the field the request resolved to (a request
    # may omit the name or use a legacy one), its kind and unit, and whether
    # the distance mask took effect — a map without measurement positions has
    # nothing to mask against and is evaluated whole, whatever the threshold.
    field_name_used, field = ep_map.resolve_field(scalar_name)
    mesh_data = {
        "areas": areas,
        "area_unit": "cm^2",
        "method": method,
        "distance_threshold_mm": distance,
        "mask_applied": distance is not None and ep_map.measurement_positions() is not None,
        "scalar_name": field_name_used,
        "scalar_kind": field.kind,
        "scalar_unit": field.unit,
    }

    # Convert mesh_data to JSON string
    json_raw = flask_json.dumps(mesh_data)

    # Replace NaN with null in the JSON string (just a safeguard, should be redundant now)
    json_raw = re.sub(r"\bNaN\b", "null", json_raw)

    return app.response_class(response=json_raw, status=200, mimetype="application/json")


@app.route("/colormaps", methods=["POST"])
@jwt_required()
@admin_only
def create_colormap():
    data = request.get_json()
    name = data.get("name")
    colors = data.get("colors")
    intervals = data.get("intervals")
    use_gradient = data.get("use_gradient", True)
    annotations = data.get("annotations")
    is_relative = data.get("is_relative", False)
    clipping = data.get("clipping", True)  # Add clipping

    if not name or not colors:
        return jsonify({"msg": "Name and colors are required"}), 400

    if intervals and len(intervals) != len(colors):
        return jsonify({"msg": "Intervals length must match colors length"}), 400

    if annotations and len(annotations) != len(intervals):
        return jsonify({"msg": "Annotations length must match intervals length"}), 400

    with get_db_session() as session:
        existing_colormap = ColormapModel.find_by_name(name, session)
        if existing_colormap:
            return jsonify({"msg": "Colormap with this name already exists"}), 400

        colormap = ColormapModel(
            name=name,
            colors=colors,
            intervals=intervals,
            use_gradient=use_gradient,
            annotations=annotations,
            is_relative=is_relative,
            clipping=clipping,  # Set clipping
        )
        colormap.create(session)
        colormap_serializable = colormap.to_dict()

    return jsonify(colormap_serializable), 201


@app.route("/colormaps", methods=["GET"])
@jwt_required()
def list_colormaps():
    with get_db_session() as session:
        colormaps = session.query(ColormapModel).all()
        colormaps_serializable = [colormap.to_dict() for colormap in colormaps]
    return jsonify(colormaps_serializable)


@app.route("/colormaps/<string:name>", methods=["GET"])
@jwt_required()
def get_colormap_by_name(name):
    with get_db_session() as session:
        colormap = ColormapModel.find_by_name(name, session)
        if not colormap:
            return jsonify({"msg": "Colormap not found"}), 404
        return jsonify(colormap.to_dict())


@app.route("/colormaps/<int:id>", methods=["PUT"])
@jwt_required()
@admin_only
def update_colormap(id):
    data = request.get_json()
    name = data.get("name")
    colors = data.get("colors")
    intervals = data.get("intervals")
    use_gradient = data.get("use_gradient", True)
    annotations = data.get("annotations")
    is_relative = data.get("is_relative", False)
    clipping = data.get("clipping", True)  # Add clipping

    if not name or not colors:
        return jsonify({"msg": "Name and colors are required"}), 400

    if intervals and len(intervals) != len(colors):
        return jsonify({"msg": "Intervals length must match colors length"}), 400

    if annotations and len(annotations) != len(intervals):
        return jsonify({"msg": "Annotations length must match intervals length"}), 400

    with get_db_session() as session:
        colormap = ColormapModel.find_by_id(id, session)
        if not colormap:
            return jsonify({"msg": "Colormap not found"}), 404

        colormap.update(
            session,
            name=name,
            colors=colors,
            intervals=intervals,
            use_gradient=use_gradient,
            annotations=annotations,
            is_relative=is_relative,
            clipping=clipping,
        )
        return jsonify(colormap.to_dict())


@app.route("/colormaps/<int:id>", methods=["DELETE"])
@jwt_required()
@admin_only
def delete_colormap(id):
    with get_db_session() as session:
        colormap = ColormapModel.find_by_id(id, session)
        if not colormap:
            return jsonify({"msg": "Colormap not found"}), 404
        colormap.delete(session)
    return jsonify({"msg": "Colormap deleted successfully"}), 200


@app.route("/reports", methods=["GET"])
@jwt_required()
def get_reports():
    """
    Fetch all reports from the database.
    """
    with get_db_session() as session:
        reports = session.query(ReportModel).all()

        # Use the to_dict method for serialization
        reports_serializable = [report.to_dict() for report in reports]

        return jsonify(reports_serializable), 200


@app.route("/reports/<int:report_id>", methods=["DELETE"])
@jwt_required()
@writes
def delete_report(report_id):
    """
    Delete a report by ID.
    """
    with get_db_session() as session:
        report = session.query(ReportModel).filter_by(id=report_id).first()
        if not report:
            return jsonify({"error": "Report not found"}), 404

        session.delete(report)
        session.commit()
        return jsonify({"message": "Report deleted successfully"}), 200


@app.route("/save_report", methods=["POST"])
@jwt_required()
@writes
def save_report():
    """
    Save a new report with the provided data.
    """
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "A JSON report object is required."}), 400

    report_name = data.get("report_name")
    colormap_id = data.get("colormap_id")
    colormap_name = data.get("colormap_name")
    datatype = data.get("datatype") or None
    map_ids = data.get("map_ids", [])
    additional_data = data.get("additional_data", {})
    if not isinstance(additional_data, dict):
        return jsonify({"error": "additional_data must be an object."}), 400
    method = data.get("method", additional_data.get("method", "triangle_mean"))
    if method not in AREA_METHODS:
        return jsonify({"error": f"Area method must be one of {', '.join(AREA_METHODS)}."}), 400
    try:
        distance = checked_distance(data.get("distance", None if method == "openep" else 5.0))
    except ValueError:
        return jsonify({"error": "Distance must be null or a finite nonnegative number."}), 400

    # Validate input
    if not isinstance(report_name, str) or not report_name.strip():
        return jsonify({"error": "Report name is required."}), 400
    if not isinstance(map_ids, list) or not map_ids:
        return jsonify({"error": "Map IDs must be a non-empty list."}), 400

    # Ensure additional_data contains required information
    additional_data.update(
        {
            "report_name": report_name,
            "colormap_id": colormap_id,
            "colormap_name": colormap_name,
            "datatype": datatype,
            "distance": distance,
            "method": method,
        }
    )

    with get_db_session() as session:
        bounds = []
        if colormap_id is not None:
            try:
                colormap = session.get(ColormapModel, int(colormap_id))
            except (TypeError, ValueError):
                colormap = None
            if colormap is None:
                return jsonify({"error": "Colormap not found."}), 400
            bounds = list(colormap.intervals or [])
        additional_data["area_interval_bounds"] = bounds
        try:
            # Create and save the report
            new_report = ReportModel(map_ids=map_ids, additional_data=additional_data)
            new_report.create(session)
            return jsonify({"message": "Report saved successfully."}), 200
        except Exception as e:
            return jsonify({"error": f"Failed to save report: {str(e)}"}), 500


def _build_report_excel(report_id):
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill

    """
    Background worker: loads map data, computes areas, writes Excel to disk,
    and updates the report status in the DB.
    """

    def _set_status(status, extra=None):
        with get_db_session() as s:
            r = s.query(ReportModel).filter_by(id=report_id).first()
            if r:
                d = dict(r.additional_data or {})
                d["status"] = status
                if extra:
                    d.update(extra)
                r.additional_data = d
                flag_modified(r, "additional_data")

    try:
        # --- load everything from DB ---
        with get_db_session() as session:
            report = session.query(ReportModel).filter_by(id=report_id).first()
            if not report:
                return

            additional = dict(report.additional_data or {})
            report_name = additional.get("report_name", f"report_{report_id}")
            datatype = additional.get("datatype") or None
            analysis = report.analysis_settings()
            method = analysis["method"]
            distance = analysis["distance"]
            if distance is not None:
                distance = float(distance)
            colormap_id = additional.get("colormap_id")
            map_ids = list(report.map_ids)

            bounds = additional.get("area_interval_bounds")
            if bounds is None:
                # Reports saved before snapshots used the current colormap on every run.
                colormap = session.get(ColormapModel, int(colormap_id)) if colormap_id else None
                bounds = list(colormap.intervals or []) if colormap else []
            interval_pairs = list(zip(bounds[:-1], bounds[1:], strict=True))
            interval_labels = [f"{float(lo)}–{float(hi)}" for lo, hi in interval_pairs]

            ep_maps = {}
            meta_info = {}
            attr_data = {}
            for mid in map_ids:
                m = session.query(EPMapModel).filter_by(id=mid).first()
                if m is not None:
                    ep_maps[mid] = m.to_epmap(include_points=True)
                    meta_info[mid] = {"study": m.study_name, "name": m.map_name}
                epa = session.query(EPMapAttributes).filter_by(map_id=mid).first()
                attr_data[mid] = epa.get_all_attributes() if epa else {}

            # collect all attribute keys in stable order
            attr_keys = list(dict.fromkeys(k for mid in map_ids for k in attr_data.get(mid, {})))

        # --- heavy computation (outside DB session) ---
        rows = []
        map_settings = []
        for mid in map_ids:
            if mid not in ep_maps:
                rows.append(
                    {
                        "ID": mid,
                        "Study": "—",
                        "Map Name": "Not found",
                        "Total Area (cm²)": None,
                        "Min": None,
                        "Max": None,
                        "Mean": None,
                        "Std": None,
                    }
                )
                continue
            try:
                ep = ep_maps[mid]
                scalar_name = datatype or ep.primary_scalar()
                # The registered name the request resolves to (a legacy
                # "act" / "vol" names another field), not an identity test on
                # the value array: get_scalar returns a masked copy for a field
                # that carries a vendor status.
                resolved = ep.resolve_field(scalar_name) if scalar_name else None
                field_name = resolved[0] if resolved else scalar_name
                field = ep.scalar_fields.get(field_name)
                masked = distance is not None and ep.measurement_positions() is not None
                map_settings.append((mid, field_name, field.unit if field else None, masked))
                area_values = ep.calculate_areas_for_intervals(
                    interval_pairs, scalar_name=datatype, distance=distance, method=method
                )
                total_area = ep.area_of_surface()
                min_s, max_s, avg_s, std_s = ep.get_scalar_statistics(scalar_name=datatype)

                # Relative thresholds need a positive finite reference. Keep
                # absolute results for fields with no such reference.
                if np.isfinite(max_s) and max_s > 0:
                    rel_pairs = [
                        (lo / 100.0 * float(max_s), hi / 100.0 * float(max_s))
                        for lo, hi in interval_pairs
                    ]
                    rel_area_values = ep.calculate_areas_for_intervals(
                        rel_pairs, scalar_name=datatype, distance=distance, method=method
                    )
                else:
                    rel_area_values = [None] * len(interval_pairs)

                row = {
                    "ID": mid,
                    "Study": ep.study_name,
                    "Map Name": ep.map_name,
                    "Total Area (cm²)": float(total_area),
                    "Min": float(min_s),
                    "Max": float(max_s),
                    "Mean": float(avg_s),
                    "Std": float(std_s),
                }
                for label, a_abs, a_rel in zip(interval_labels, area_values, rel_area_values):  # noqa: B905
                    row[f"{label} (abs)"] = (
                        float(a_abs) if a_abs is not None and not np.isnan(a_abs) else None
                    )
                    row[f"{label} (rel)"] = (
                        float(a_rel) if a_rel is not None and not np.isnan(a_rel) else None
                    )
                for ak in attr_keys:
                    row[ak] = attr_data.get(mid, {}).get(ak)
                rows.append(row)
            except Exception as e:
                print(f"[report {report_id}] Error on map {mid}: {e}")
                rows.append(
                    {
                        "ID": mid,
                        "Study": meta_info.get(mid, {}).get("study", "—"),
                        "Map Name": meta_info.get(mid, {}).get("name", "—"),
                        "Error": str(e),
                    }
                )

        # --- build Excel ---
        paired_labels = []
        for label in interval_labels:
            paired_labels.append(f"{label} (abs)")
            paired_labels.append(f"{label} (rel)")
        headers = (
            ["ID", "Study", "Map Name", "Total Area (cm²)", "Min", "Max", "Mean", "Std"]
            + paired_labels
            + attr_keys
        )

        if any("Error" in row for row in rows) and "Error" not in headers:
            headers.append("Error")

        wb = openpyxl.Workbook()
        ws = wb.active
        # Preserve the display name in the workbook while respecting Excel's name limits.
        sheet_name = re.sub(r"[\\/*?:\[\]]", "_", report_name).strip("'")[:31]
        ws.title = (
            sheet_name if sheet_name and sheet_name.casefold() != "analysis settings" else "Results"
        )
        settings = wb.create_sheet("Analysis settings")
        rules = {
            "triangle_mean": "Whole faces, mean of finite vertices; lower bound included, upper excluded except the largest.",
            "piecewise_linear": "Linear contours on faces with three finite vertices; constant faces include the lower bound and the largest upper bound.",
            "openep": "Whole faces with three finite vertices. The face mean must lie strictly between the bounds of each interval.",
        }
        settings.append(("Area method", method))
        settings.append(("Interval rule", rules[method]))
        settings.append(("Distance cutoff (mm)", "Unmasked" if distance is None else distance))
        settings.append(
            (
                "Mask rule",
                "Exclude vertices farther than the cutoff from a projected measurement vertex. A map without measurement positions is unmasked.",
            )
        )
        settings.append(
            (
                "Interval areas",
                "cm². Absolute bounds use the map scalar unit. Relative bounds use percentages of the map maximum. Relative cells are blank without a positive finite maximum.",
            )
        )
        settings.append(
            (
                "Total area",
                "Geometric surface area in cm², including regions without scalar measurements.",
            )
        )
        settings.append(())
        settings.append(("Map ID", "Scalar field", "Scalar unit", "Mask applied"))
        for settings_row in map_settings:
            settings.append(settings_row)
        settings.column_dimensions["A"].width = 24
        settings.column_dimensions["B"].width = 82
        settings.column_dimensions["C"].width = 16
        settings.column_dimensions["D"].width = 16
        for row in range(1, 7):
            settings.cell(row, 1).font = Font(bold=True)
            settings.cell(row, 2).alignment = Alignment(wrap_text=True, vertical="center")
            settings.row_dimensions[row].height = 34

        header_fill = PatternFill("solid", fgColor="1A1D2E")
        for col, h in enumerate(headers, start=1):
            cell = ws.cell(row=1, column=col, value=h)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center")

        for row in rows:
            ws.append([row.get(h) for h in headers])

        for col in ws.columns:
            width = max((len(str(c.value)) if c.value is not None else 0) for c in col)
            ws.column_dimensions[col[0].column_letter].width = min(width + 4, 40)

        from werkzeug.utils import secure_filename

        safe_name = secure_filename(report_name) or "report"
        filename = f"{report_id}_{safe_name}.xlsx"
        filepath = os.path.join(REPORTS_DIR, filename)
        wb.save(filepath)

        _set_status("ready", {"excel_file": filename})
        print(f"[report {report_id}] Done: {filepath}")

    except Exception as e:
        print(f"[report {report_id}] Failed: {e}")
        _set_status("error", {"error": str(e)})


@app.route("/reports/<int:report_id>/generate", methods=["POST"])
@jwt_required()
@writes
def generate_report(report_id):
    """Start background Excel generation; returns 202 immediately."""
    with get_db_session() as session:
        report = session.query(ReportModel).filter_by(id=report_id).first()
        if not report:
            return jsonify({"error": "Report not found."}), 404
        # Mark as generating right away
        data = dict(report.additional_data or {})
        data["status"] = "generating"
        data.pop("error", None)
        report.additional_data = data
        flag_modified(report, "additional_data")

    threading.Thread(target=_build_report_excel, args=(report_id,), daemon=True).start()
    return jsonify({"message": "Report generation started."}), 202


@app.route("/reports/<int:report_id>/status", methods=["GET"])
@jwt_required()
def report_status(report_id):
    """Return the generation status and, if ready, the filename."""
    with get_db_session() as session:
        report = session.query(ReportModel).filter_by(id=report_id).first()
        if not report:
            return jsonify({"error": "Report not found."}), 404
        additional = report.additional_data or {}
        return jsonify(
            {
                "status": additional.get("status"),  # generating | ready | error | None
                "excel_file": additional.get("excel_file"),
                "error": additional.get("error"),
            }
        )


@app.route("/reports/<int:report_id>/download", methods=["GET"])
@jwt_required()
def download_report(report_id):
    """Serve a previously generated report Excel file."""
    with get_db_session() as session:
        report = session.query(ReportModel).filter_by(id=report_id).first()
        if not report:
            return jsonify({"error": "Report not found."}), 404
        filename = (report.additional_data or {}).get("excel_file")

    if not filename:
        return jsonify({"error": "Report has not been generated yet."}), 404

    filepath = os.path.join(REPORTS_DIR, filename)
    if not os.path.exists(filepath):
        return jsonify({"error": "Report file missing on disk."}), 404

    return send_file(
        filepath,
        as_attachment=True,
        download_name=filename,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


def main():
    """CLI entry point for ``pulse-ep-server``.

    All settings are read via :func:`pulse_ep.core.config.get_settings`,
    so they can be supplied through environment variables (``PULSE_EP_*``),
    a ``.env`` file, or — for backwards compatibility — ``config.ini``.
    """
    from pulse_ep.core.config import reset_settings
    from pulse_ep.core.database import init_db

    # Pick up any env mutations made by the surrounding process / launcher
    # *after* this module was first imported (e.g. by ``docker run -e``).
    reset_settings()
    settings = get_settings()

    try:
        init_db()
    except Exception as exc:
        print(f"WARNING: init_db skipped — {exc}")

    app.run(host=settings.host, port=settings.port, debug=settings.debug)


@app.route("/waveforms/<int:waveform_id>/download", methods=["GET"])
@jwt_required()
def download_waveform(waveform_id):
    """Download stored samples as Parquet, with channel and timing metadata."""
    from pathlib import Path

    from flask import send_file

    from pulse_ep.core.models import WaveformModel

    root = (get_settings().waveform_store_dir or "").strip()
    if not root:
        return jsonify({"error": "Waveform store is not configured"}), 503
    with get_db_session() as session:
        row = session.query(WaveformModel).filter_by(id=waveform_id).first()
        if row is None:
            return jsonify({"error": "Waveform not found"}), 404
        path = (Path(root) / row.data_uri).resolve()
        if not path.is_relative_to(Path(root).resolve()) or not path.is_file():
            return jsonify({"error": "Waveform file unavailable"}), 404
        return send_file(path, as_attachment=True, download_name=f"waveform-{waveform_id}.parquet")


if __name__ == "__main__":
    main()
