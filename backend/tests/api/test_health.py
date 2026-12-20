def test_live(client):
    r = client.get("/api/v1/health/live")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok" and body["environment"] == "test"


def test_ready_never_claims_unwired_services_are_ok(client):
    body = client.get("/api/v1/health/ready").json()
    assert set(body["services"]) == {"postgres", "mongodb", "qdrant"}
    assert "ok" not in body["services"].values()


def test_openapi_available(client):
    r = client.get("/api/v1/openapi.json")
    assert r.status_code == 200
    assert "/api/v1/health/live" in r.json()["paths"]


def test_unknown_route_uses_error_envelope(client):
    r = client.get("/api/v1/nope")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "http_error"
