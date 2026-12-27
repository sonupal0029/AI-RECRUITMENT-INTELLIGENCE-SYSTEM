from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def test_live(client: TestClient) -> None:
    r = client.get("/api/v1/health/live")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok" and body["environment"] == "test"


def test_ready_never_claims_unwired_services_are_ok(client: TestClient) -> None:
    body = client.get("/api/v1/health/ready").json()
    assert set(body["services"]) == {"postgres", "mongodb", "qdrant"}
    assert "ok" not in body["services"].values()


def test_openapi_disabled_by_default(settings: Settings) -> None:
    app = create_app(settings)
    client = TestClient(app, raise_server_exceptions=False)

    assert client.get("/docs").status_code == 404
    assert client.get("/redoc").status_code == 404
    assert client.get("/api/v1/openapi.json").status_code == 404


def test_openapi_available_when_explicitly_enabled() -> None:
    settings = Settings(_env_file=None, environment="test", api_docs_enabled=True)
    app = create_app(settings)
    client = TestClient(app, raise_server_exceptions=False)

    r = client.get("/api/v1/openapi.json")
    assert r.status_code == 200
    assert "/api/v1/health/live" in r.json()["paths"]
    assert client.get("/docs").status_code == 200
    assert client.get("/redoc").status_code == 200


def test_unknown_route_uses_error_envelope(client: TestClient) -> None:
    r = client.get("/api/v1/nope")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "http_error"
