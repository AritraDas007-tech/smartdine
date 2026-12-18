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


def test_root_redirects_to_admin_login():
    """Tests that GET / redirects to /admin/login.html."""
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["location"] == "/admin/login.html"


def test_static_frontend_pages_served_by_fastapi():
    """Tests that frontend HTML and shared JS assets are served by the single FastAPI server."""
    for path in (
        "/admin/login.html",
        "/customer/?t=sample_token",
        "/customer/menu.html",
        "/customer/cart.html",
        "/customer/track.html",
        "/kitchen/index.html",
        "/waiter/index.html",
        "/shared/api.js",
    ):
        resp = client.get(path)
        assert resp.status_code == 200, f"Expected 200 for {path}, got {resp.status_code}"
