from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_health_endpoint_success():
    """Tests that GET /health returns 200 OK and expected keys."""
    response = client.get("/health")
    assert response.status_code == 200

    data = response.json()
    assert data["status"] == "ok"
    assert data["service"] == "SmartDine AI"
    assert data["database"] in ["connected", "unavailable"]


def test_cors_headers_allowed_origin():
    """Tests that CORS headers are returned for allowed frontend origin."""
    origin = "http://localhost:8080"
    response = client.get("/health", headers={"Origin": origin})

    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == origin


def test_cors_preflight_options():
    """Tests CORS preflight OPTIONS request."""
    origin = "http://localhost:8080"
    headers = {
        "Origin": origin,
        "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "Content-Type",
    }
    response = client.options("/health", headers=headers)

    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == origin
    assert "GET" in response.headers.get("access-control-allow-methods", "")
