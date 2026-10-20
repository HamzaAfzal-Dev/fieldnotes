from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="FIELDNOTES_",
        env_file=Path(__file__).resolve().parents[1] / ".env",
        extra="ignore",
        hide_input_in_errors=True,
    )
    environment: Literal["local", "test", "production"] = "local"
    database_url: str = "postgresql+psycopg://fieldnotes:local-app-only@127.0.0.1:55432/fieldnotes"
    origin: str = "http://127.0.0.1:5180"
    session_secret: str = "local-only-synthetic-data-secret-change-before-hosting"
    blob_root: Path = Path(__file__).resolve().parents[3] / ".data" / "source-blobs"
    upload_max_bytes: int = 2_000_000
    source_max_chars: int = 2_000_000
    source_workspace_bytes: int = 100_000_000
    source_pending_limit: int = 3
    embedding_backend: Literal["off", "local", "fake"] = "off"
    embedding_root: Path = Path(__file__).resolve().parents[3] / ".data" / "embedding-model"
    answer_backend: Literal["off", "fake", "ollama", "groq"] = "off"
    answer_model: Literal["qwen3:1.7b", "qwen3:8b", "qwen3.5:4b"] = "qwen3:1.7b"
    answer_models: str = ""
    groq_api_key: SecretStr | None = Field(default=None, repr=False, exclude=True)
    groq_api_key_file: Path = Path(__file__).resolve().parents[3] / ".data" / "groq-api-key"
    answer_daily_tokens: int = 20_000
    answer_max_output_tokens: int = 768
    answer_timeout_seconds: int = 60
    answer_daily_requests: int = 20
    answer_daily_units: int = 200_000
    password_auth_enabled: bool = False
    contact_email: str = ""
    credential_encryption_key_file: Path = (
        Path(__file__).resolve().parents[3] / ".data" / "credential-encryption-key"
    )
    groq_credential_revision: str | None = Field(default=None, repr=False, exclude=True)
    oidc_issuer: str | None = None
    oidc_metadata_url: str | None = None
    oidc_client_id: str | None = None
    oidc_client_secret: str | None = None

    @model_validator(mode="after")
    def production_configuration(self) -> "Settings":
        from urllib.parse import urlparse

        if (
            not (1 <= self.upload_max_bytes <= 25 * 1024 * 1024)
            or not (1 <= self.source_max_chars <= 2_000_000)
            or self.source_workspace_bytes < self.upload_max_bytes
            or not (1 <= self.source_pending_limit <= 20)
        ):
            raise ValueError("Invalid source admission limits")
        if not (
            1 <= self.answer_daily_requests <= 1000
            and 10_000 <= self.answer_daily_units <= 10_000_000
        ):
            raise ValueError("Invalid answer limits")
        if not (
            8192 <= self.answer_daily_tokens <= 1_000_000
            and 128 <= self.answer_max_output_tokens <= 1500
            and 5 <= self.answer_timeout_seconds <= 3600
        ):
            raise ValueError("Invalid local generation limits")
        if self.answer_backend in {"fake", "ollama", "groq"} and self.environment == "production":
            raise ValueError("Experimental answer providers are local/test only")
        if self.answer_models:
            allowed = self.answer_models.split(",")
            if (
                len(set(allowed)) != len(allowed)
                or not set(allowed) <= {"qwen3:8b", "qwen3.5:4b"}
                or self.answer_model not in allowed
                or self.answer_backend != "ollama"
            ):
                raise ValueError("Invalid local answer model selection")
        elif self.answer_model != "qwen3:1.7b":
            raise ValueError("Selected model must be explicitly allowlisted")
        origin = urlparse(self.origin)
        if (
            not origin.hostname
            or origin.scheme not in {"http", "https"}
            or any(char.isspace() for char in self.origin)
            or origin.username
            or origin.password
            or origin.query
            or origin.fragment
            or origin.path not in {"", "/"}
            or self.origin.endswith("/")
        ):
            raise ValueError("Origin must be a bare scheme and authority without a trailing slash")
        configured = [
            self.oidc_issuer,
            self.oidc_metadata_url,
            self.oidc_client_id,
            self.oidc_client_secret,
        ]
        if any(configured):
            if not all(configured):
                raise ValueError("OIDC requires issuer, discovery URL, client ID and client secret")
            for value in [self.oidc_issuer, self.oidc_metadata_url]:
                parsed = urlparse(value or "")
                if (
                    not parsed.hostname
                    or any(char.isspace() for char in (value or ""))
                    or parsed.username
                    or parsed.password
                    or parsed.query
                    or parsed.fragment
                ):
                    raise ValueError("Invalid OIDC configuration URL")
                if parsed.scheme != "https" and not (
                    self.environment == "test"
                    and parsed.scheme == "http"
                    and parsed.hostname in {"localhost", "127.0.0.1"}
                ):
                    raise ValueError("OIDC requires HTTPS; HTTP loopback is test-only")
        if self.embedding_backend == "fake" and self.environment != "test":
            raise ValueError("Fake embeddings are restricted to tests")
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
