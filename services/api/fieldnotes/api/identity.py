from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse

import httpx
from authlib.integrations.base_client import OAuthError
from authlib.integrations.starlette_client import OAuth
from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from joserfc.errors import JoseError
from sqlalchemy import Engine, delete, select

from fieldnotes.config import Settings
from fieldnotes.domain.access import DomainError
from fieldnotes.domain.identity import LoginStateStore, admit_login, establish_session
from fieldnotes.persistence.schema import memberships, sessions, users, workspaces


def identity_router(
    engine: Engine, config: Settings, actor: Callable[[Request], str]
) -> tuple[APIRouter, OAuth]:
    router = APIRouter(prefix="/api/v1")
    oauth = OAuth(cache=LoginStateStore(engine))
    if config.oidc_metadata_url:
        oauth.register(
            "identity",
            server_metadata_url=config.oidc_metadata_url,
            client_id=config.oidc_client_id,
            client_secret=config.oidc_client_secret,
            client_kwargs={
                "scope": "openid profile",
                "code_challenge_method": "S256",
                "timeout": 10,
            },
        )

    def failed(reason: str) -> RedirectResponse:
        return RedirectResponse(config.origin + "/library?auth_error=" + reason, status_code=303)

    def signed_in(request: Request, user_id: str) -> None:
        with engine.begin() as conn:
            sid = establish_session(conn, user_id, request.session.get("sid"))
        request.session.clear()
        request.session["sid"] = sid

    async def provider() -> Any:
        if not config.oidc_metadata_url:
            raise DomainError(503, "identity_not_configured")
        client = oauth.identity
        metadata = await client.load_server_metadata()
        if metadata.get("issuer") != config.oidc_issuer:
            raise ValueError("Unexpected discovery issuer")
        for field in ["authorization_endpoint", "token_endpoint", "jwks_uri"]:
            endpoint = urlparse(metadata.get(field, ""))
            if endpoint.username or endpoint.password or endpoint.fragment or not endpoint.hostname:
                raise ValueError("Invalid provider endpoint")
            if endpoint.scheme != "https" and not (
                config.environment == "test"
                and endpoint.scheme == "http"
                and endpoint.hostname in {"localhost", "127.0.0.1"}
            ):
                raise ValueError("HTTPS provider endpoint required")
        # Restrict the initial integration to asymmetric RS256. Never accept an
        # algorithm simply because a token or discovery document advertises it.
        if "RS256" not in metadata.get("id_token_signing_alg_values_supported", ["RS256"]):
            raise ValueError("RS256 provider support required")
        client.server_metadata["id_token_signing_alg_values_supported"] = ["RS256"]
        return client

    @router.get("/auth/config")
    def auth_config() -> dict[str, Any]:
        return {
            "local_login": config.environment == "local" and not config.password_auth_enabled,
            "password_login": config.password_auth_enabled,
            "guest_access": config.password_auth_enabled,
            "contact_email": config.contact_email,
            "oidc": bool(config.oidc_metadata_url),
        }

    @router.post("/auth/local")
    def local_login(request: Request) -> dict[str, str]:
        if config.environment != "local" or config.password_auth_enabled:
            raise DomainError(404, "not_found")
        if request.client is None or request.client.host not in {"127.0.0.1", "::1", "testclient"}:
            raise DomainError(403, "local_only")
        with engine.connect() as conn:
            exists = conn.execute(
                select(users.c.id).where(users.c.id == "local-researcher")
            ).first()
        if not exists:
            raise DomainError(503, "run_local_seed_first")
        signed_in(request, "local-researcher")
        return {"status": "authenticated"}

    @router.post("/auth/login")
    async def login(request: Request) -> dict[str, str]:
        if not config.oidc_metadata_url:
            raise DomainError(503, "identity_not_configured")
        with engine.begin() as conn:
            allowed = admit_login(
                conn, request.client.host if request.client else "unknown", config.session_secret
            )
        if not allowed:
            raise DomainError(429, "login_rate_limited")
        try:
            client = await provider()
            response = await client.authorize_redirect(
                request, config.origin + "/api/v1/auth/callback"
            )
            return {"authorization_url": str(response.headers["location"])}
        except (OAuthError, httpx.HTTPError, ValueError, KeyError):
            raise DomainError(503, "identity_unavailable") from None

    @router.get("/auth/callback")
    async def callback(request: Request) -> RedirectResponse:
        if not config.oidc_metadata_url:
            raise DomainError(503, "identity_not_configured")
        state = request.query_params.get("state", "")
        marker = "_state_identity_" + state
        if not state or len(state) > 256 or marker not in request.session:
            return failed("failed")
        if request.query_params.get("error"):
            if marker in request.session:
                await oauth.cache.delete(marker)
                request.session.pop(marker, None)
            return failed("failed")
        # No token, code, nonce, provider error description or private identifier is
        # reflected to the browser or logged. The UI accepts only these fixed codes.
        try:
            client = await provider()
            token = await client.authorize_access_token(
                request,
                claims_options={
                    "iss": {"essential": True, "value": config.oidc_issuer},
                    "sub": {"essential": True},
                },
                leeway=30,
            )
            identity = token.get("userinfo")
            if (
                not token.get("id_token")
                or not identity
                or not isinstance(identity.get("sub"), str)
                or not identity["sub"]
            ):
                return failed("failed")
            with engine.connect() as conn:
                user_id = conn.execute(
                    select(users.c.id).where(
                        users.c.issuer == config.oidc_issuer, users.c.subject == identity["sub"]
                    )
                ).scalar_one_or_none()
            if user_id is None:
                return failed("not_provisioned")
            signed_in(request, user_id)
        except DomainError:
            return failed("not_provisioned")
        except (OAuthError, JoseError, ValueError, KeyError, TypeError):
            return failed("failed")
        except httpx.HTTPError:
            return failed("unavailable")
        return RedirectResponse(config.origin + "/library", status_code=303)

    @router.post("/auth/logout")
    def logout(request: Request) -> dict[str, str]:
        with engine.begin() as conn:
            conn.execute(delete(sessions).where(sessions.c.id == request.session.get("sid")))
        request.session.clear()
        return {"status": "signed_out"}

    @router.get("/me")
    def me(request: Request) -> dict[str, Any]:
        user_id = actor(request)
        with engine.connect() as conn:
            person = conn.execute(select(users).where(users.c.id == user_id)).mappings().one()
            spaces = (
                conn.execute(
                    select(workspaces.c.id, workspaces.c.name)
                    .join(memberships, memberships.c.workspace_id == workspaces.c.id)
                    .where(memberships.c.user_id == user_id, memberships.c.status == "active")
                )
                .mappings()
                .all()
            )
        return {
            "id": user_id,
            "display_name": person["display_name"],
            "workspaces": [dict(row) for row in spaces],
            "local": config.environment == "local",
        }

    return router, oauth
