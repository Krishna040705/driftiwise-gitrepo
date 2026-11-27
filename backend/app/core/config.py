from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "DRIFTWISE"
    APP_ENV: str = "development"
    DEBUG: bool = True

    JWT_SECRET_KEY: str = "dev-only-insecure-secret-change-me-in-production-32bytes"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    BOOTSTRAP_ADMIN_EMAIL: str = "admin@driftwise.local"
    BOOTSTRAP_ADMIN_PASSWORD: str = "ChangeMeAdmin!2026"
    BOOTSTRAP_ADMIN_NAME: str = "System Administrator"

    DATABASE_URL: str = "sqlite:///./driftwise.db"

    STORAGE_ROOT: str = str(Path(__file__).resolve().parents[3])
    UPLOAD_MAX_MB: int = 50

    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    MQTT_ENABLED: bool = False
    MQTT_BROKER_HOST: str = "localhost"
    MQTT_BROKER_PORT: int = 1883
    MQTT_TOPIC_PREFIX: str = "driftwise/devices"

    SEED_DEMO_DATA: bool = True

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origins_list(self) -> List[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def storage_path(self) -> Path:
        return Path(self.STORAGE_ROOT).resolve()

    @property
    def uploads_dir(self) -> Path:
        p = self.storage_path / "data" / "uploads"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def processed_dir(self) -> Path:
        p = self.storage_path / "data" / "processed"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def samples_dir(self) -> Path:
        p = self.storage_path / "data" / "samples"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def models_dir(self) -> Path:
        p = self.storage_path / "artifacts" / "models"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def quantized_dir(self) -> Path:
        p = self.storage_path / "artifacts" / "quantized"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def exports_dir(self) -> Path:
        p = self.storage_path / "artifacts" / "exports"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def reports_dir(self) -> Path:
        p = self.storage_path / "reports"
        p.mkdir(parents=True, exist_ok=True)
        return p


settings = Settings()
