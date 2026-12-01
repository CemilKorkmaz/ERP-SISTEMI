"""Uygulama ayarları (12-factor: tümü ortam değişkeniyle ezilebilir)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    # Genel
    app_name: str = "Fırın ERP"
    env: str = "dev"
    log_level: str = "INFO"
    demo_mode: bool = True

    # Veritabanı
    database_url: str = "sqlite+aiosqlite:///./data/erp.db"

    # Kimlik doğrulama
    jwt_secret: str = "dev-only-insecure-secret-change-me"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 720

    # MQTT
    mqtt_host: str = "127.0.0.1"
    mqtt_port: int = 1883
    mqtt_username: str | None = None
    mqtt_password: str | None = None
    mqtt_tls: bool = False
    mqtt_ca_cert: str | None = None
    mqtt_client_id: str = "erp-backend"
    mqtt_topic_prefix: str = "erp/v1"

    # Veri yaşam döngüsü
    retention_days: int = 30
    stale_after_seconds: int = 20

    # Demo / seed
    seed_demo: bool = True

    # Web (React build çıktısı)
    web_dist: str = str(BASE_DIR.parent / "web" / "dist")

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def cors_origins(self) -> list[str]:
        # Dev'de Vite (5173) ve önizleme alan adları serbest; üretimde daraltın.
        return ["*"] if self.env != "prod" else []


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
