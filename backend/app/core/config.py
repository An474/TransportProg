import os
import secrets
from pathlib import Path
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
BASE_PROJECT_DIR = BASE_BACKEND_DIR.parent
DEFAULT_DB_PATH = (BASE_BACKEND_DIR / "data" / "transport.db").as_posix()
DEFAULT_BACKUP_PATH = (BASE_PROJECT_DIR / "Backups").as_posix()
DEFAULT_UPLOAD_PATH = (BASE_BACKEND_DIR / "data" / "uploads").as_posix()
SETTINGS_FILE_PATH = (BASE_BACKEND_DIR / "data" / "settings.json").as_posix()
SECRET_KEY_FILE = BASE_BACKEND_DIR / "data" / ".secret_key"


def _load_or_create_secret_key() -> str:
    """Returns SECRET_KEY from environment or persists a cryptographically random key."""
    env_key = os.getenv("SECRET_KEY", "").strip()
    if env_key:
        return env_key
    SECRET_KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    if SECRET_KEY_FILE.exists():
        stored = SECRET_KEY_FILE.read_text(encoding="utf-8").strip()
        if len(stored) >= 32:
            return stored
    generated = secrets.token_hex(32)
    SECRET_KEY_FILE.write_text(generated, encoding="utf-8")
    return generated


class Settings(BaseSettings):
    PROJECT_NAME: str = "Информационная система транспортного отдела"
    API_V1_STR: str = "/api/v1"
    SECRET_KEY: str = ""
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 24 hours
    CORS_ORIGINS: str = os.getenv("CORS_ORIGINS", "*")
    BACKUP_RETENTION_COUNT: int = 30

    # Versioning & GitHub
    APP_VERSION: str = "1.1.0"
    GITHUB_REPO: str = os.getenv("GITHUB_REPO", "An474/TransportProg")
    GITHUB_TOKEN: str = os.getenv("GITHUB_TOKEN", "")
    AUTO_RESTART_ON_UPDATE: bool = True

    # SQLite default, or postgresql+psycopg2://user:password@localhost/transport_db in cloud
    DATABASE_URL: str = os.getenv("DATABASE_URL", f"sqlite:///{DEFAULT_DB_PATH}")
    BACKUP_DIR: str = os.getenv("BACKUP_DIR", DEFAULT_BACKUP_PATH)
    UPLOAD_DIR: str = os.getenv("UPLOAD_DIR", DEFAULT_UPLOAD_PATH)
    SETTINGS_FILE: str = os.getenv("SETTINGS_FILE", SETTINGS_FILE_PATH)

    @field_validator("SECRET_KEY", mode="before")
    @classmethod
    def ensure_non_empty_secret_key(cls, v):
        if v is None or not str(v).strip():
            return _load_or_create_secret_key()
        return str(v).strip()

    model_config = SettingsConfigDict(
        env_file=(str(BASE_PROJECT_DIR / ".env"), str(BASE_BACKEND_DIR / ".env")),
        case_sensitive=True,
        extra="ignore",
    )


settings = Settings()
