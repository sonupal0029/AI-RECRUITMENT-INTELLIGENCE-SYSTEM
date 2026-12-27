import json
import logging

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.errors import ConflictError, NotFoundError, register_exception_handlers
from app.core.logging import JsonFormatter


def _app() -> TestClient:
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/nf")
    def nf() -> None:
        raise NotFoundError("no such job", details={"id": 7})

    @app.get("/cf")
    def cf() -> None:
        raise ConflictError("duplicate resume")

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("secret internals")

    @app.get("/int/{n}")
    def num(n: int) -> int:
        return n

    return TestClient(app, raise_server_exceptions=False)


def test_app_errors_map_to_status_and_envelope() -> None:
    c = _app()
    r = c.get("/nf")
    assert r.status_code == 404
    assert r.json() == {
        "error": {
            "code": "not_found",
            "message": "no such job",
            "details": {"id": 7},
        }
    }
    assert c.get("/cf").status_code == 409


def test_unhandled_error_hides_internals() -> None:
    r = _app().get("/boom")
    assert r.status_code == 500
    assert "secret internals" not in r.text


def test_validation_error_envelope() -> None:
    r = _app().get("/int/abc")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_failed"


def test_json_formatter_includes_extras() -> None:
    rec = logging.LogRecord("t", logging.INFO, __file__, 1, "hello %s", ("x",), None)
    setattr(rec, "job_id", 5)
    out = json.loads(JsonFormatter().format(rec))
    assert out["msg"] == "hello x" and out["job_id"] == 5 and out["level"] == "INFO"
