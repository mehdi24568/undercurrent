"""Runtime configuration, read from environment variables and an optional `.env` file. Everything has a working default."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(REPO_ROOT / ".env"), env_file_encoding="utf-8", extra="ignore")

    # Paths
    data_dir: Path = Field(default=REPO_ROOT / "data", alias="UC_DATA_DIR")
    frontend_dist: Path = Field(default=REPO_ROOT / "frontend" / "dist", alias="UC_FRONTEND_DIST")

    # Server
    host: str = Field(default="127.0.0.1", alias="UC_HOST")
    port: int = Field(default=8000, alias="UC_PORT")
    cors_origins: str = Field(default="http://localhost:5173,http://127.0.0.1:5173", alias="UC_CORS_ORIGINS")
    log_level: str = Field(default="INFO", alias="UC_LOG_LEVEL")
    max_upload_mb: int = Field(default=200, alias="UC_MAX_UPLOAD_MB", ge=1, le=2000)

    # When set, the server answers only a browser that has opened /?key=<this value> once
    access_key: str = Field(default="", alias="UC_ACCESS_KEY")
    # Desktop shell: every request must carry this per-session token (cookie or header)
    desktop_token: str = Field(default="", alias="UC_DESKTOP_TOKEN")

    # Sources. Nothing is requested while this is false
    online: bool = Field(default=True, alias="UC_ONLINE")
    sec_user_agent: str = Field(default="", alias="SEC_USER_AGENT")
    chain_rpc_url: str = Field(default="https://ethereum-rpc.publicnode.com", alias="UC_CHAIN_RPC_URL")
    chain_timeout_seconds: float = Field(default=15.0, alias="UC_CHAIN_TIMEOUT_SECONDS", gt=0, le=60)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
