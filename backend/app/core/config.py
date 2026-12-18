from pathlib import Path
from typing import List, Union
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "SmartDine AI"
    APP_ENV: str = "development"
    BACKEND_HOST: str = "127.0.0.1"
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

    # CORS origins allowed to access the backend API
    CORS_ORIGINS: Union[List[str], str] = [
        "http://localhost:8080",
        "http://127.0.0.1:8080",
    ]

    # JWT Authentication settings
    JWT_SECRET_KEY: str = "smartdine-dev-secret-key-change-in-production-2026-minimum-32-chars"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # Customer table sessions (Phase 4)
    SESSION_TIMEOUT_HOURS: int = 3
    RATE_LIMIT_PER_MIN: int = 30

    # File uploads and frontend URL
    UPLOAD_DIR: str = str(Path(__file__).resolve().parents[2] / "uploads")
    MAX_UPLOAD_SIZE_MB: int = 2
    FRONTEND_URL: str = "http://localhost:8080"

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def assemble_cors_origins(cls, v: Union[str, List[str]]) -> List[str]:
        if isinstance(v, str) and not v.startswith("["):
            return [i.strip() for i in v.split(",") if i.strip()]
        elif isinstance(v, list):
            return v
        return ["http://localhost:8080", "http://127.0.0.1:8080"]

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


settings = Settings()
