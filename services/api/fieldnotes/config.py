from pathlib import Path
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="FIELDNOTES_",
        env_file=Path(__file__).resolve().parents[1] / ".env",
        extra="ignore",
    )
    environment: Literal["local", "test", "production"] = "local"
    database_url: str = "postgresql+psycopg://fieldnotes:local-app-only@127.0.0.1:55432/fieldnotes"
    origin: str = "http://127.0.0.1:5180"
    session_secret: str = "local-only-synthetic-data-secret-change-before-hosting"
    oidc_metadata_url: str | None = None
    oidc_client_id: str | None = None
    oidc_client_secret: str | None = None

    @model_validator(mode="after")
    def production_configuration(self) -> "Settings":
        from urllib.parse import urlparse

        if self.environment != "production":
            if urlparse(self.origin).hostname not in {"127.0.0.1", "localhost"}:
                raise ValueError("Local and test environments require a loopback origin")
        elif (
            not self.origin.startswith("https://")
            or len(self.session_secret) < 32
            or self.session_secret.startswith("local-only")
            or not self.oidc_metadata_url
            or not self.oidc_metadata_url.startswith("https://")
            or not self.oidc_client_id
            or not self.oidc_client_secret
        ):
            raise ValueError("Production requires HTTPS, a session secret and OIDC configuration")
        return self
