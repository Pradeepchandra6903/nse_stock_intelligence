"""Application configuration via environment variables."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    project_root: Path = Path(__file__).resolve().parent.parent
    cache_dir: Path = Path("data/cache")
    output_dir: Path = Path("outputs")
    indices_dir: Path = Path("data/indices")

    fyers_app_id: str = ""
    fyers_secret_id: str = ""
    fyers_redirect_uri: str = "https://127.0.0.1:5000/"
    fyers_access_token: str = ""

    screener_delay_seconds: float = 1.2
    fyers_concurrency: int = 5

    database_url: str = "postgresql+asyncpg://nse:nse@localhost:5432/nse_intelligence"
    database_url_sync: str = "postgresql://nse:nse@localhost:5432/nse_intelligence"
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"

    default_top_n: int = 15
    min_listing_years: int = 3
    min_daily_value_inr: float = 10_000_000.0

    price_ttl_hours: int = 24
    fundamentals_ttl_days: int = 15
    sentiment_ttl_hours: int = 24

    # Data quality
    max_missing_pct: float = 0.20

    # Alerts
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_to: str = ""
    alerts_on_scan: bool = False

    @property
    def cache_path(self) -> Path:
        p = self.project_root / self.cache_dir
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def output_path(self) -> Path:
        p = self.project_root / self.output_dir
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def indices_path(self) -> Path:
        p = self.project_root / self.indices_dir
        p.mkdir(parents=True, exist_ok=True)
        return p


settings = Settings()
