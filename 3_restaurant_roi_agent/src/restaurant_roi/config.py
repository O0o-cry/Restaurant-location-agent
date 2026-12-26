from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

PACKAGE_DIR = Path(__file__).resolve().parent
DATA_DIR = PACKAGE_DIR / "data"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="RESTAURANT_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "餐饮加盟选址与投资测算 Agent"
    version: str = "1.0.0"
    engine_version: str = "1.0.0"

    db_url: str = "sqlite:///./restaurant_roi.db"

    location_provider: Literal["mock", "mcp"] = "mock"
    mcp_endpoint: str | None = None
    mcp_token: str | None = None

    llm_enabled: bool = False
    llm_api_key: str | None = None
    llm_base_url: str | None = None
    llm_model: str = "gpt-4o-mini"

    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
