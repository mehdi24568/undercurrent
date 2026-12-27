"""Runtime configuration, read from environment variables and an optional `.env` file."""

from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(REPO_ROOT / ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    # Paths
    data_dir: Path = Field(default=REPO_ROOT / "data", alias="UC_DATA_DIR")
    artifact_dir: Path = Field(default=REPO_ROOT / "artifacts", alias="UC_ARTIFACT_DIR")
    frontend_dist: Path = Field(default=REPO_ROOT / "frontend" / "dist", alias="UC_FRONTEND_DIST")
    database_url: str = Field(default="", alias="DATABASE_URL")

    # Server
    host: str = Field(default="127.0.0.1", alias="UC_HOST")
    port: int = Field(default=8000, alias="UC_PORT")
    cors_origins: str = Field(default="http://localhost:5173,http://127.0.0.1:5173", alias="UC_CORS_ORIGINS")
    log_level: str = Field(default="INFO", alias="UC_LOG_LEVEL")

    # Security
    secret_key: str = Field(default="", alias="UC_SECRET_KEY")
    auth_mode: Literal["demo", "password"] = Field(default="demo", alias="UC_AUTH_MODE")
    token_ttl_minutes: int = Field(default=720, alias="UC_TOKEN_TTL_MINUTES")
    max_upload_mb: int = Field(default=10, alias="UC_MAX_UPLOAD_MB")

    # Synthetic data
    seed: int = Field(default=20261122, alias="UC_SEED")
    n_groups: int = Field(default=600, alias="UC_N_GROUPS", ge=150, le=3000)

    # Desktop shell: when set, every request must carry this per-session token (cookie or header)
    desktop_token: str = Field(default="", alias="UC_DESKTOP_TOKEN")

    # AI (all optional; the platform works without any of these)
    ai_provider: Literal["none", "anthropic", "openai", "ollama"] = Field(default="none", alias="AI_PROVIDER")
    ollama_url: str = Field(default="http://127.0.0.1:11434", alias="OLLAMA_URL")
    ollama_model: str = Field(default="", alias="OLLAMA_MODEL")
    ollama_timeout_seconds: float = Field(default=300.0, alias="OLLAMA_TIMEOUT_SECONDS")
    allow_remote_ai: bool = Field(default=False, alias="UC_ALLOW_REMOTE_AI")
    anthropic_api_key: str = Field(default="", alias="ANTHROPIC_API_KEY")
    anthropic_model: str = Field(default="claude-opus-5-5", alias="ANTHROPIC_MODEL")
    anthropic_effort: str = Field(default="medium", alias="ANTHROPIC_EFFORT")
    openai_base_url: str = Field(default="https://api.openai.com/v1", alias="OPENAI_BASE_URL")
    openai_api_key: str = Field(default="", alias="OPENAI_API_KEY")
    openai_model: str = Field(default="", alias="OPENAI_MODEL")
    ai_timeout_seconds: float = Field(default=90.0, alias="AI_TIMEOUT_SECONDS")

    # Read-only public ledger observation; runs only when a user asks for it
    chain_live: bool = Field(default=True, alias="UC_CHAIN_LIVE")
    chain_rpc_url: str = Field(default="https://ethereum-rpc.publicnode.com", alias="UC_CHAIN_RPC_URL")
    chain_timeout_seconds: float = Field(default=15.0, alias="UC_CHAIN_TIMEOUT_SECONDS", gt=0, le=60)

    # Optional public-data connector
    sec_user_agent: str = Field(default="", alias="SEC_USER_AGENT")

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{(self.data_dir / 'undercurrent.db').as_posix()}"

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def truth_dir(self) -> Path:
        return self.data_dir / "truth"

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def effective_secret_key(self) -> str:
        # A missing key is replaced by an ephemeral one: tokens then expire on restart,
        # which is safe; install scripts write a persistent key into .env.
        if not self.secret_key:
            self.secret_key = secrets.token_urlsafe(48)
        return self.secret_key

    @property
    def ai_configured(self) -> bool:
        if self.ai_provider == "anthropic":
            return bool(self.anthropic_api_key)
        if self.ai_provider == "openai":
            return bool(self.openai_model) and (bool(self.openai_api_key) or "localhost" in self.openai_base_url
                                                or "127.0.0.1" in self.openai_base_url)
        if self.ai_provider == "ollama":
            return bool(self.ollama_model)
        return False


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
