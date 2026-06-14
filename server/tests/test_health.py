from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app, raise_server_exceptions=False)


def test_health_returns_200():
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "healthy"
    assert "version" in body
    assert "cache" in body
    assert "queue" in body
    assert "qdrant" in body


def test_health_shape():
    resp = client.get("/health")
    body = resp.json()
    assert isinstance(body["cache"]["memoryEntries"], int)
    assert isinstance(body["cache"]["maxEntries"], int)
    assert isinstance(body["queue"]["pending"], int)
    assert isinstance(body["queue"]["processing"], bool)
    assert isinstance(body["qdrant"]["reachable"], bool)
    assert isinstance(body["qdrant"]["collections"], list)


def test_request_id_header():
    resp = client.get("/health")
    assert "X-Request-Id" in resp.headers
    assert len(resp.headers["X-Request-Id"]) == 36


def test_cors_preflight():
    resp = client.options(
        "/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert resp.status_code == 200
    assert "access-control-allow-origin" in resp.headers


def test_unknown_route_returns_404():
    resp = client.get("/nonexistent")
    assert resp.status_code == 404
