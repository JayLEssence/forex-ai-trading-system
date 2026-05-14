from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Environment(StrEnum):
    DEVELOPMENT = "development"
    STAGING = "staging"
    PRODUCTION = "production"


class LogFormat(StrEnum):
    JSON = "json"
    TEXT = "text"


class PositionSizingMethod(StrEnum):
    FIXED_PERCENTAGE = "fixed_percentage"
    KELLY_CRITERION = "kelly_criterion"
    OPTIMAL_F = "optimal_f"
    FIXED_RISK = "fixed_risk"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "ForexAISystem"
    app_version: str = "1.0.0"
    environment: Environment = Environment.DEVELOPMENT
    debug: bool = False
    secret_key: str = ""
    api_v1_prefix: str = "/api/v1"

    # Database
    database_url: str = "postgresql+asyncpg://forex_user:forex_pass@localhost:5432/forex_ai_db"
    database_url_sync: str = "postgresql+psycopg2://forex_user:forex_pass@localhost:5432/forex_ai_db"
    db_pool_size: int = 20
    db_max_overflow: int = 40
    db_echo_sql: bool = False

    # Redis
    redis_url: str = "redis://localhost:6379/0"
    redis_max_connections: int = 50

    # Celery
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"

    # JWT
    jwt_secret_key: str = ""
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 30
    jwt_refresh_token_expire_days: int = 7
    jwt_issuer: str = "forex-ai-system"

    # MetaTrader 5
    mt5_account: int = 0
    mt5_password: str = ""
    mt5_server: str = "ICMarkets-Demo"
    mt5_path: str = ""
    mt5_timeout: int = 60000
    mt5_demo: bool = True

    # Telegram
    telegram_bot_token: str = "your-bot-token-here"
    telegram_webhook_url: str = ""
    telegram_admin_ids: str = ""
    telegram_allowed_users: str = "*"

    # API Keys
    alpha_vantage_api_key: str = ""
    polygon_api_key: str = ""
    news_api_key: str = ""
    fx_news_api_key: str = ""

    # Trading
    default_risk_per_trade: float = 1.0
    max_risk_per_trade: float = 3.0
    max_daily_risk: float = 10.0
    max_drawdown_percent: float = 20.0
    max_open_trades: int = 10
    default_stop_loss_pips: int = 30
    default_take_profit_pips: int = 60
    default_leverage: int = 30
    position_sizing_method: PositionSizingMethod = PositionSizingMethod.FIXED_PERCENTAGE
    allow_trading: bool = False
    demo_mode: bool = True

    # Sentry
    sentry_dsn: str = ""
    sentry_environment: str = "development"
    sentry_traces_sample_rate: float = 0.1

    # Monitoring
    prometheus_port: int = 9090
    prometheus_enabled: bool = True

    # Logging
    log_level: str = "INFO"
    log_format: LogFormat = LogFormat.JSON
    log_file: str = "logs/system.log"
    log_retention_days: int = 30
    log_max_size_mb: int = 100

    # Rate Limiting
    rate_limit_requests: int = 60
    rate_limit_period_seconds: int = 60

    # CORS
    cors_origins: str = "http://localhost:3000"
    cors_allow_credentials: bool = True

    # WebSocket
    ws_heartbeat_interval: int = 30
    ws_max_connections: int = 1000

    # Feature Flags
    enable_news_sentiment: bool = True
    enable_ml_predictions: bool = True
    enable_backtesting: bool = True
    enable_auto_trading: bool = False
    enable_dashboard: bool = True

    # Paths
    base_dir: Path = Path(__file__).resolve().parent.parent.parent
    data_dir: Path = Path(__file__).resolve().parent.parent.parent / "data"
    models_dir: Path = Path(__file__).resolve().parent.parent.parent / "data" / "models"
    logs_dir: Path = Path(__file__).resolve().parent.parent.parent / "logs"

    @field_validator("secret_key", mode="after")
    @classmethod
    def validate_secret_key(cls, v: str) -> str:
        if not v:
            raise ValueError("SECRET_KEY environment variable is required. Generate: python -c 'import secrets; print(secrets.token_hex(32))'")
        if len(v) < 32:
            raise ValueError("SECRET_KEY must be at least 32 characters long")
        return v

    @field_validator("jwt_secret_key", mode="after")
    @classmethod
    def validate_jwt_secret_key(cls, v: str) -> str:
        if not v:
            raise ValueError("JWT_SECRET_KEY environment variable is required")
        if len(v) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters long")
        return v

    @field_validator("telegram_admin_ids", mode="before")
    @classmethod
    def parse_admin_ids(cls, v: str) -> str:
        return v.replace(" ", "")

    @property
    def admin_ids_list(self) -> list[int]:
        if not self.telegram_admin_ids:
            return []
        return [int(x.strip()) for x in self.telegram_admin_ids.split(",") if x.strip().isdigit()]

    @property
    def allowed_users_list(self) -> list[str]:
        if self.telegram_allowed_users == "*":
            return ["*"]
        return [x.strip() for x in self.telegram_allowed_users.split(",")]

    @property
    def cors_origin_list(self) -> list[str]:
        return [x.strip() for x in self.cors_origins.split(",")]

    @property
    def is_production(self) -> bool:
        return self.environment == Environment.PRODUCTION

    @property
    def is_development(self) -> bool:
        return self.environment == Environment.DEVELOPMENT

    @property
    def database_url_async(self) -> str:
        return self.database_url

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._ensure_directories()

    def _ensure_directories(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
