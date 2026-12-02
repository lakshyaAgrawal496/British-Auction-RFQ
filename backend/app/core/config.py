from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    """Runtime configuration. Override with environment variables or a .env file."""

    app_name: str = "British Auction RFQ System"
    database_url: str = f"sqlite+aiosqlite:///{BACKEND_DIR / 'british_auction.db'}"
    # How often the background monitor checks for auctions that must be closed.
    monitor_interval_seconds: float = 1.0
    frontend_dir: Path = PROJECT_DIR / "frontend"
    cors_origins: list[str] = ["*"]

    model_config = SettingsConfigDict(env_prefix="RFQ_", env_file=".env", extra="ignore")


settings = Settings()
