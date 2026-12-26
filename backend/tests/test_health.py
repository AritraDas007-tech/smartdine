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
        "/customer/index.html?t=sample_token",
        "/customer/index.css",
        "/customer/index.js",
        "/customer/menu.html",
        "/customer/menu.css",
        "/customer/menu.js",
        "/customer/cart.html",
        "/customer/cart.css",
        "/customer/cart.js",
        "/customer/track.html",
        "/customer/track.css",
        "/customer/track.js",
        "/customer/payment.html",
        "/customer/payment.css",
        "/customer/payment.js",
        "/customer/review/index.html",
        "/customer/review/review.css",
        "/customer/review/review.js",
        "/kitchen/index.html",
        "/waiter/index.html",
        "/shared/base.css",
        "/shared/api.js",
        "/shared/websocket.js",
    ):
        resp = client.get(path)
        assert resp.status_code == 200, f"Expected 200 for {path}, got {resp.status_code}"


def test_get_app_base_url_and_qr_url_resolution(monkeypatch):
    """Tests get_app_base_url priority: BASE_URL -> APP_BASE_URL -> non-loopback request -> LAN IP -> 127.0.0.1."""
    from types import SimpleNamespace
    from app.core import config as cfg
    from app.core.qr import build_customer_table_url

    # 1. Explicit BASE_URL takes highest priority
    monkeypatch.setattr(cfg.settings, "BASE_URL", "http://192.168.50.10:8000/")
    monkeypatch.setattr(cfg.settings, "APP_BASE_URL", "http://192.168.50.99:8000/")
    assert build_customer_table_url("abc.def.ghi") == "http://192.168.50.10:8000/customer/?t=abc.def.ghi"

    # 2. Legacy APP_BASE_URL fallback when BASE_URL is empty
    monkeypatch.setattr(cfg.settings, "BASE_URL", "")
    assert build_customer_table_url("abc.def.ghi") == "http://192.168.50.99:8000/customer/?t=abc.def.ghi"

    # 3. Non-loopback request.base_url when both are empty
    monkeypatch.setattr(cfg.settings, "APP_BASE_URL", "")
    req_lan = SimpleNamespace(base_url="http://192.168.88.5:8000/")
    assert build_customer_table_url("abc.def.ghi", request=req_lan) == "http://192.168.88.5:8000/customer/?t=abc.def.ghi"

    # 4. Loopback request.base_url falls back to detected LAN IPv4
    monkeypatch.setattr(cfg, "detect_lan_ip", lambda: "192.168.1.42")
    req_local = SimpleNamespace(base_url="http://127.0.0.1:8000/")
    assert build_customer_table_url("abc.def.ghi", request=req_local) == "http://192.168.1.42:8000/customer/?t=abc.def.ghi"

    # 5. Offline fallback to http://127.0.0.1:8000
    monkeypatch.setattr(cfg, "detect_lan_ip", lambda: None)
    assert build_customer_table_url("abc.def.ghi") == "http://127.0.0.1:8000/customer/?t=abc.def.ghi"


def test_base_url_changed_and_unchanged_state_file(tmp_path):
    """Tests startup state tracking for BASE_URL changed vs unchanged using a temp file."""
    from app.main import sync_base_url_state

    state_file = tmp_path / ".last_base_url"

    # Initial run (no state file yet) -> treated as changed
    assert sync_base_url_state(state_file, "http://192.168.1.10:8000") is True
    assert state_file.read_text(encoding="utf-8") == "http://192.168.1.10:8000"

    # BASE_URL unchanged
    assert sync_base_url_state(state_file, "http://192.168.1.10:8000") is False

    # BASE_URL changed
    assert sync_base_url_state(state_file, "http://192.168.2.25:8000") is True
    assert state_file.read_text(encoding="utf-8") == "http://192.168.2.25:8000"


def test_stale_base_url_ip_warning(monkeypatch):
    """Tests warning when configured BASE_URL points to an IP not assigned to this machine."""
    from app.core import config as cfg

    monkeypatch.setattr(cfg, "get_local_ipv4_addresses", lambda: {"192.168.1.13"})
    monkeypatch.setattr(cfg, "detect_lan_ip", lambda: "192.168.1.13")

    assert cfg.check_configured_base_url_ip("http://192.168.1.13:8000") is None
    warning = cfg.check_configured_base_url_ip("http://192.168.99.99:8000")
    assert warning is not None
    assert "192.168.99.99" in warning
