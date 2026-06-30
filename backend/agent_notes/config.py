from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="AGENT_NOTES_",
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    data_dir: Path = Path("./backend/data")
    jwt_secret: str = "dev-secret-change-me"
    jwt_expires_min: int = 1440

    llm_provider: Literal["mock", "anthropic"] = "mock"
    llm_model: str = "claude-sonnet-4-6"

    maintain_interval: int = 0  # seconds; 0 disables proactive maintenance
    cors_origins: str = "http://localhost:5173"

    @property
    def files_dir(self) -> Path:
        return self.data_dir / "files"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "meta.sqlite"

    @property
    def memory_dir(self) -> Path:
        return self.data_dir / "memory"

    def ensure_dirs(self) -> None:
        for p in (self.data_dir, self.files_dir, self.memory_dir):
            p.mkdir(parents=True, exist_ok=True)


def load_settings() -> Settings:
    return Settings()
