"""Run the published MCP server against two synthetic maps, without a network listener.

Only the test data store and HTTP transport are replaced. Requests still pass through
Flask's production routes, JWT checks, MCP gate, ORM and numerical implementation.
The in-memory SQLite fixture stores PostgreSQL array columns as JSON; it cannot
measure PostgreSQL performance, database migrations or network overhead.
"""

from __future__ import annotations

import os
import secrets
import sys
from contextlib import ExitStack, contextmanager, redirect_stdout
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
from flask_jwt_extended import create_access_token
from sqlalchemy import JSON, create_engine
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[2]


@contextmanager
def deployment(directory):
    # Every query uses the test-only engine created below.
    env = {
        "PULSE_EP_ENV_FILE": os.devnull,
        "PULSE_EP_CONFIG": os.devnull,
        "PULSE_EP_JWT_SECRET_KEY": secrets.token_hex(32),
        "PULSE_EP_MCP_ENABLED": "1",
        "PULSE_EP_REPORTS_DIR": str(directory / "reports"),
        "PULSE_EP_WAVEFORM_STORE_DIR": str(directory / "waveforms"),
    }
    with patch.dict(os.environ, env):
        from pulse_ep.core import database
        from pulse_ep.core.config import reset_settings
        from pulse_ep.core.importers.base import commit_plan, detect_vendor, prepare_plan
        from pulse_ep.core.importers.source import source_for
        from pulse_ep.core.models import Base, persist_study
        from pulse_ep.mcp.client import PulseEpClient

        reset_settings()
        app = import_module("pulse_ep.server.app").app
        engine = create_engine("sqlite:///:memory:")
        test_columns = [
            c
            for t in Base.metadata.tables.values()
            for c in t.columns
            if isinstance(c.type, (ARRAY, JSONB))
        ]
        with ExitStack() as stack:
            for column in test_columns:
                stack.enter_context(patch.object(column, "type", JSON()))
            stack.enter_context(patch.object(database, "_Session", lambda: Session(engine)))
            Base.metadata.create_all(engine)
            decoded = {}
            for map_id, vendor in enumerate(("carto", "ensite"), start=1):
                source = source_for(
                    ROOT / "tests" / "fixtures" / "synthetic" / vendor / "synthetic_study"
                )
                importer = detect_vendor(source)
                (study,) = commit_plan(importer, prepare_plan(importer, source), source)
                (decoded[map_id],) = study.epmaps
                with Session(engine) as session:
                    persist_study(session, study)
            with app.app_context():
                token = create_access_token(
                    identity="synthetic-reader", additional_claims={"role": "readonly"}
                )
            client = PulseEpClient(base_url="http://synthetic.test", token=token)
            local = httpx.Client(transport=httpx.WSGITransport(app=app), base_url=client.base_url)
            client._session.close()
            client._session = local
            stack.callback(local.close)
            stack.callback(engine.dispose)
            yield client, local, {"Authorization": f"Bearer {token}"}, decoded


def serve():
    from pulse_ep.mcp.anonymize import Anonymiser
    from pulse_ep.mcp.server import build_server
    from pulse_ep.mcp.tools import Tools

    with TemporaryDirectory() as directory, ExitStack() as stack:
        # Importers print progress; stdio stdout is reserved for protocol frames.
        with redirect_stdout(sys.stderr):
            client, _, _, _ = stack.enter_context(deployment(Path(directory)))
        downloads = os.environ.get("PULSE_TEST_DOWNLOAD_DIR", directory)
        build_server(Tools(client, Anonymiser(), downloads), True).run()


if __name__ == "__main__":
    serve()
