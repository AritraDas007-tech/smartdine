import ipaddress
import os
import socket
from pathlib import Path
from typing import Any, Optional, Set, Tuple
from urllib.parse import urlparse
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "SmartDine AI"
    APP_ENV: str = "development"
    BACKEND_HOST: str = "0.0.0.0"
    BACKEND_PORT: int = 8000

    # Default to local SQLite; override with MySQL via DATABASE_URL in .env
    DATABASE_URL: str = "sqlite:///./smartdine.db"

    @field_validator("DATABASE_URL", mode="after")
    @classmethod
    def resolve_sqlite_url(cls, v: str) -> str:
        if v.startswith("sqlite:///./") or v == "sqlite:///smartdine.db":
            root_dir = Path(__file__).resolve().parents[3]
            db_name = v.replace("sqlite:///./", "").replace("sqlite:///", "")
            db_path = (root_dir / db_name).as_posix()
            return f"sqlite:///{db_path}"
        return v

    # JWT Authentication settings
    JWT_SECRET_KEY: str = "smartdine-dev-secret-key-change-in-production-2026-minimum-32-chars"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # Customer table sessions (Phase 4)
    SESSION_TIMEOUT_HOURS: int = 3
    RATE_LIMIT_PER_MIN: int = 30

    # File uploads and optional base URL override for QR codes (auto-detected if empty)
    UPLOAD_DIR: str = str(Path(__file__).resolve().parents[2] / "uploads")
    MAX_UPLOAD_SIZE_MB: int = 2
    BASE_URL: str = ""
    APP_BASE_URL: str = ""
    DEFAULT_GSTIN: str = ""

    model_config = SettingsConfigDict(
        env_file=str(Path(__file__).resolve().parents[3] / ".env"),
        env_file_encoding="utf-8",
        extra="ignore"
    )


settings = Settings()

_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "testserver"}


def detect_lan_ip() -> Optional[str]:
    """
    Detects the current non-loopback LAN IPv4 address of this machine.
    Returns None if no LAN IPv4 address can be determined.
    """
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            ip = sock.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except OSError:
        pass

    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = str(info[4][0])
            if ip and not ip.startswith("127."):
                return ip
    except OSError:
        pass

    return None


def get_local_ipv4_addresses() -> Set[str]:
    """Returns all non-loopback IPv4 addresses currently assigned to this machine."""
    ips: Set[str] = set()
    detected = detect_lan_ip()
    if detected:
        ips.add(detected)
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = str(info[4][0])
            if ip and not ip.startswith("127."):
                ips.add(ip)
    except OSError:
        pass
    return ips


def check_configured_base_url_ip(base_url: str) -> Optional[str]:
    """
    Checks whether `base_url` uses a literal IPv4 address that is not currently
    assigned to this laptop. Returns a warning message if stale, else None.
    """
    parsed = urlparse(base_url)
    host = parsed.hostname
    if not host:
        return None
    try:
        addr = ipaddress.IPv4Address(host)
    except ValueError:
        return None

    if addr.is_loopback or str(addr) == "0.0.0.0":
        return None

    local_ips = get_local_ipv4_addresses()
    if str(addr) not in local_ips:
        current = detect_lan_ip() or "none detected"
        return (
            f"Configured BASE_URL ({base_url}) points to IP {host}, which is not "
            f"assigned to this machine (current LAN IP: {current}). "
            "Mobile devices may fail to connect until BASE_URL is updated or cleared."
        )
    return None


def resolve_app_base_url(request: Optional[Any] = None) -> Tuple[str, str]:
    """
    Determines the application base URL and its source in priority order:
      1. BASE_URL (from OS env or .env)
      2. APP_BASE_URL (legacy alias from OS env or .env)
      3. request.base_url (if Request is provided and uses a non-loopback host)
      4. Automatically detected current LAN IPv4 address with BACKEND_PORT
      5. Fallback to http://127.0.0.1:<BACKEND_PORT>
    """
    configured_base = settings.BASE_URL.strip().rstrip("/")
    if configured_base:
        source = "OS env (BASE_URL)" if os.environ.get("BASE_URL", "").strip() else ".env (BASE_URL)"
        return configured_base, source

    configured_app = settings.APP_BASE_URL.strip().rstrip("/")
    if configured_app:
        source = "OS env (APP_BASE_URL)" if os.environ.get("APP_BASE_URL", "").strip() else ".env (APP_BASE_URL)"
        return configured_app, source

    if request is not None and getattr(request, "base_url", None) is not None:
        req_url = str(request.base_url).strip().rstrip("/")
        parsed = urlparse(req_url)
        if req_url and parsed.hostname and parsed.hostname.lower() not in _LOCAL_HOSTS:
            return req_url, "request.base_url"

    lan_ip = detect_lan_ip()
    if lan_ip:
        return f"http://{lan_ip}:{settings.BACKEND_PORT}", "auto-detected LAN IP"

    return f"http://127.0.0.1:{settings.BACKEND_PORT}", "default fallback"


def get_app_base_url(request: Optional[Any] = None) -> str:
    """Returns the resolved application base URL."""
    base_url, _ = resolve_app_base_url(request)
    return base_url
