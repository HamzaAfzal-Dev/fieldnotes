import pytest
from pydantic import ValidationError

from fieldnotes.config import Settings

VALID = {
    "environment": "production",
    "origin": "https://fieldnotes.test",
    "session_secret": "synthetic-configuration-secret-at-least-32",
    "oidc_issuer": "https://identity.test",
    "oidc_metadata_url": "https://identity.test/.well-known/openid-configuration",
    "oidc_client_id": "synthetic-client",
    "oidc_client_secret": "synthetic-private-secret-sentinel",
}


@pytest.mark.parametrize(
    "change",
    [
        {"origin": "http://fieldnotes.test"},
        {"origin": "https://"},
        {"origin": "https://fieldnotes.test/path"},
        {"origin": "https://fieldnotes.test/"},
        {"origin": "https://fieldnotes.test?redirect=https://untrusted.test"},
        {"origin": "https://name:password@fieldnotes.test"},
        {"oidc_issuer": None},
        {"oidc_issuer": "http://identity.test"},
        {"oidc_metadata_url": "https://name:password@identity.test/discovery"},
        {"oidc_metadata_url": "https://identity.test/discovery?secret=sensitive"},
        {"session_secret": "too-short"},
        {"answer_backend": "fake"},
        {"answer_backend": "ollama"},
        {"answer_backend": "groq"},
        {"oidc_client_secret": None},
    ],
)
def test_unsafe_production_configuration_fails_without_secret_echo(
    change: dict[str, str | None],
) -> None:
    with pytest.raises(ValidationError) as error:
        Settings(**{**VALID, **change})  # type: ignore[arg-type]
    assert "synthetic-private-secret-sentinel" not in str(error.value)


def test_loopback_oidc_is_test_only_and_partial_config_is_rejected() -> None:
    local = {
        **VALID,
        "environment": "test",
        "origin": "http://127.0.0.1:5182",
        "oidc_issuer": "http://127.0.0.1:9191",
        "oidc_metadata_url": "http://127.0.0.1:9191/.well-known/openid-configuration",
    }
    assert Settings(**local).environment == "test"  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        Settings(**{**local, "environment": "local"})  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        Settings(oidc_client_id="partial-only")
