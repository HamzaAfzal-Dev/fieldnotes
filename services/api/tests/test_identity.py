import asyncio
import base64
import hashlib
import hmac
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, update

from fieldnotes.api.main import create_app
from fieldnotes.config import Settings
from fieldnotes.domain.access import DomainError
from fieldnotes.domain.identity import (
    LOGIN_LIMIT,
    LoginStateStore,
    admit_login,
    establish_session,
    provision,
    set_access,
)
from fieldnotes.persistence.schema import (
    auth_states,
    auth_throttles,
    memberships,
    now,
    sessions,
    users,
    workspaces,
)
from tests.oidc_provider import SyntheticOIDC


@pytest.fixture
def identity(tenant: dict[str, Any]) -> Any:
    provider = SyntheticOIDC()
    config = Settings(
        environment="production",
        origin="https://fieldnotes.test",
        database_url=str(tenant["engine"].url.render_as_string(hide_password=False)),
        session_secret="synthetic-identity-session-" + tenant["workspace"],
        oidc_issuer=provider.issuer,
        oidc_metadata_url=provider.issuer + "/.well-known/openid-configuration",
        oidc_client_id="fieldnotes-synthetic",
        oidc_client_secret="synthetic-client-secret",
    )
    with tenant["admin"].begin() as conn:
        conn.execute(
            update(users)
            .where(users.c.id == tenant["user"])
            .values(issuer=provider.issuer, subject="synthetic-researcher")
        )
    app = create_app(config)
    app.state.oauth.identity.client_kwargs["transport"] = httpx.ASGITransport(app=provider.app)
    state_keys: list[str] = []
    with TestClient(app, base_url=config.origin, headers={"Origin": config.origin}) as client:
        yield {
            "client": client,
            "provider": provider,
            "config": config,
            "app": app,
            "state_keys": state_keys,
            **{k: v for k, v in tenant.items() if k != "client"},
        }
    app.state.engine.dispose()
    # Expire/remove only this fixture's OIDC state and admission buckets.
    with tenant["admin"].begin() as conn:
        conn.execute(delete(auth_states).where(auth_states.c.key.in_(state_keys)))
        keys = [
            hmac.new(config.session_secret.encode(), peer.encode(), hashlib.sha256).hexdigest()
            for peer in ["testclient", "synthetic-direct-peer"]
        ]
        conn.execute(delete(auth_throttles).where(auth_throttles.c.key.in_(keys)))


def start(identity: dict[str, Any]) -> tuple[dict[str, str], str]:
    response = identity["client"].post("/api/v1/auth/login", follow_redirects=False)
    assert response.status_code == 200
    assert response.json()["authorization_url"].startswith(
        identity["provider"].issuer + "/authorize?"
    )
    params = {
        key: value[0]
        for key, value in parse_qs(urlparse(response.json()["authorization_url"]).query).items()
    }
    identity["state_keys"].append("_state_identity_" + params["state"])
    return params, identity["client"].cookies.get("fieldnotes_session")


def finish(
    identity: dict[str, Any],
    params: dict[str, str],
    subject: str = "synthetic-researcher",
    fault: str = "",
) -> Any:
    code = identity["provider"].issue(params, subject, fault)
    return identity["client"].get(
        "/api/v1/auth/callback",
        params={"code": code, "state": params["state"]},
        follow_redirects=False,
    )


def test_real_signed_oidc_flow_rotation_cookie_and_workspace_denial(
    identity: dict[str, Any],
) -> None:
    client = identity["client"]
    assert client.post("/api/v1/auth/local").status_code == 404
    assert client.get("/api/v1/auth/login").status_code == 405
    assert (
        client.post("/api/v1/auth/login", headers={"Origin": "https://untrusted.test"}).status_code
        == 403
    )
    params, cookie = start(identity)
    # A signed cookie is not encryption: verify that PKCE/nonce stay in PostgreSQL.
    contents = json.loads(base64.b64decode(cookie.split(".")[0]))
    assert list(contents) == ["_state_identity_" + params["state"]]
    assert set(next(iter(contents.values()))) == {"exp"}
    accepted = finish(identity, params)
    assert (
        accepted.status_code == 303
        and accepted.headers["location"] == "https://fieldnotes.test/library"
    )
    assert all(
        value in accepted.headers["set-cookie"].lower()
        for value in ["secure", "httponly", "samesite=lax"]
    )
    assert "synthetic-access-token" not in accepted.headers["set-cookie"]
    assert client.get("/api/v1/me").json()["id"] == identity["user"]
    assert client.get(f"/api/v1/workspaces/{identity['other']}/notes").status_code == 404
    old_cookie = client.cookies.get("fieldnotes_session")
    params, _ = start(identity)
    assert finish(identity, params).status_code == 303
    new_cookie = client.cookies.get("fieldnotes_session")
    assert new_cookie != old_cookie
    client.cookies.set("fieldnotes_session", old_cookie, domain="fieldnotes.test", path="/")
    assert client.get("/api/v1/me").status_code == 401
    client.cookies.set("fieldnotes_session", new_cookie, domain="fieldnotes.test", path="/")
    assert client.post("/api/v1/auth/logout").status_code == 200
    client.cookies.set("fieldnotes_session", new_cookie, domain="fieldnotes.test", path="/")
    assert client.get("/api/v1/me").status_code == 401


@pytest.mark.parametrize(
    "fault",
    [
        "signature",
        "issuer",
        "audience",
        "nonce",
        "expired",
        "missing_subject",
        "missing_expiry",
        "azp",
        "missing_token",
        "provider",
    ],
)
def test_invalid_identity_never_establishes_session(identity: dict[str, Any], fault: str) -> None:
    params, _ = start(identity)
    response = finish(identity, params, fault=fault)
    assert response.status_code == 303 and response.headers["location"].endswith(
        "auth_error=failed"
    )
    assert "synthetic-private-provider-detail" not in str(response.headers)
    assert identity["client"].get("/api/v1/me").status_code == 401
    with identity["engine"].connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(sessions)
                .where(sessions.c.user_id == identity["user"])
            )
            == 1
        )  # only tenant fixture session


def test_state_missing_cross_browser_expired_and_replayed(identity: dict[str, Any]) -> None:
    client, provider = identity["client"], identity["provider"]
    params, cookie = start(identity)
    with TestClient(identity["app"], base_url=identity["config"].origin) as stranger:
        code = provider.issue(params)
        result = stranger.get(
            "/api/v1/auth/callback",
            params={"code": code, "state": params["state"]},
            follow_redirects=False,
        )
        assert result.headers["location"].endswith("auth_error=failed")
    assert provider.token_requests == 0
    assert finish(identity, params).headers["location"].endswith("/library")
    client.cookies.set("fieldnotes_session", cookie, domain="fieldnotes.test", path="/")
    assert finish(identity, params).headers["location"].endswith("auth_error=failed")
    assert provider.token_requests == 1
    params, _ = start(identity)
    with identity["admin"].begin() as conn:
        conn.execute(
            update(auth_states)
            .where(auth_states.c.key.in_(identity["state_keys"]))
            .values(expires_at=now() - timedelta(seconds=1))
        )
    assert finish(identity, params).headers["location"].endswith("auth_error=failed")
    assert provider.token_requests == 1
    assert (
        client.get("/api/v1/auth/callback", follow_redirects=False)
        .headers["location"]
        .endswith("auth_error=failed")
    )


def test_unprovisioned_and_revoked_accounts_have_no_auto_signup(identity: dict[str, Any]) -> None:
    params, _ = start(identity)
    assert (
        finish(identity, params, subject="unprovisioned")
        .headers["location"]
        .endswith("auth_error=not_provisioned")
    )
    with identity["engine"].begin() as conn:
        set_access(conn, identity["provider"].issuer, identity["user"], False)
    params, _ = start(identity)
    assert finish(identity, params).headers["location"].endswith("auth_error=not_provisioned")
    with identity["engine"].begin() as conn:
        set_access(conn, identity["provider"].issuer, identity["user"], True)
    params, _ = start(identity)
    assert finish(identity, params).headers["location"].endswith("/library")


def test_discovery_outage_mismatch_and_request_limits(identity: dict[str, Any]) -> None:
    identity["provider"].discovery_issuer = "https://untrusted.test"
    assert identity["client"].post("/api/v1/auth/login").status_code == 503
    with identity["engine"].begin() as conn:
        conn.execute(
            delete(auth_throttles).where(
                auth_throttles.c.key
                == hmac.new(
                    identity["config"].session_secret.encode(), b"testclient", hashlib.sha256
                ).hexdigest()
            )
        )

    def admit(_: int) -> bool:
        with identity["engine"].begin() as conn:
            return admit_login(conn, "synthetic-direct-peer", identity["config"].session_secret)

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(admit, range(LOGIN_LIMIT + 4))) == LOGIN_LIMIT
    with identity["engine"].begin() as conn:
        conn.execute(
            update(auth_throttles)
            .where(
                auth_throttles.c.key
                == hmac.new(
                    identity["config"].session_secret.encode(),
                    b"synthetic-direct-peer",
                    hashlib.sha256,
                ).hexdigest()
            )
            .values(expires_at=now() - timedelta(seconds=1))
        )
    assert admit(0)
    for _ in range(LOGIN_LIMIT):
        assert identity["client"].post("/api/v1/auth/login").status_code == 503
    refused = identity["client"].post(
        "/api/v1/auth/login", headers={"X-Forwarded-For": "192.0.2.55"}
    )
    assert refused.status_code == 429 and refused.json()["error"]["code"] == "login_rate_limited"


def test_one_use_state_claim_across_workers(identity: dict[str, Any]) -> None:
    store = LoginStateStore(identity["engine"])
    asyncio.run(store.set("synthetic-one-use", "synthetic-value", 600))
    with ThreadPoolExecutor(max_workers=2) as pool:
        values = list(pool.map(lambda _: asyncio.run(store.get("synthetic-one-use")), range(2)))
    assert values.count("synthetic-value") == 1 and values.count(None) == 1


def test_provisioning_is_atomic_idempotent_and_revocation_ends_sessions(
    identity: dict[str, Any],
) -> None:
    with identity["engine"].begin() as conn:
        result = provision(
            conn, identity["provider"].issuer, "synthetic-researcher", "Not renamed", "Not replaced"
        )
        assert result == {
            "user_id": identity["user"],
            "workspace_id": identity["workspace"],
            "created": False,
        }

    def add(_: int) -> dict[str, Any]:
        with identity["engine"].begin() as conn:
            return provision(
                conn,
                identity["provider"].issuer,
                "new-synthetic-owner",
                "Synthetic owner",
                "Synthetic workspace",
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = list(pool.map(add, range(2)))
    assert first["user_id"] == second["user_id"] and first["created"] != second["created"]
    try:
        params, _ = start(identity)
        finish(identity, params)
        with identity["engine"].begin() as conn:
            set_access(conn, identity["provider"].issuer, identity["user"], False)
        assert identity["client"].get("/api/v1/me").status_code == 401
        with identity["engine"].begin() as conn:
            set_access(conn, identity["provider"].issuer, identity["user"], True)
        assert identity["client"].get("/api/v1/me").status_code == 401

        def concurrent_login() -> int:
            try:
                with identity["engine"].begin() as conn:
                    establish_session(conn, identity["user"], None)
                return 200
            except DomainError as exc:
                return exc.status

        def concurrent_revoke() -> None:
            with identity["engine"].begin() as conn:
                set_access(conn, identity["provider"].issuer, identity["user"], False)

        with ThreadPoolExecutor(max_workers=2) as pool:
            login, revoked = pool.submit(concurrent_login), pool.submit(concurrent_revoke)
            assert login.result(timeout=10) in {200, 403}
            revoked.result(timeout=10)
        with identity["engine"].connect() as conn:
            assert (
                conn.scalar(
                    select(func.count())
                    .select_from(sessions)
                    .where(sessions.c.user_id == identity["user"])
                )
                == 0
            )
    finally:
        with identity["admin"].begin() as conn:
            conn.execute(delete(memberships).where(memberships.c.user_id == first["user_id"]))
            conn.execute(delete(workspaces).where(workspaces.c.id == first["workspace_id"]))
            conn.execute(delete(users).where(users.c.id == first["user_id"]))


def test_cancellation_consumes_state_and_provider_outage_is_redacted(
    identity: dict[str, Any],
) -> None:
    params, cookie = start(identity)
    denied = identity["client"].get(
        "/api/v1/auth/callback",
        params={
            "state": params["state"],
            "error": "access_denied",
            "error_description": "synthetic-private-provider-detail",
        },
        follow_redirects=False,
    )
    assert denied.headers["location"].endswith("auth_error=failed")
    identity["client"].cookies.set("fieldnotes_session", cookie, domain="fieldnotes.test", path="/")
    assert finish(identity, params).headers["location"].endswith("auth_error=failed")
    assert identity["provider"].token_requests == 0

    def unavailable(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("synthetic-private-network-detail", request=request)

    identity["app"].state.oauth.identity.server_metadata.clear()
    identity["app"].state.oauth.identity.client_kwargs["transport"] = httpx.MockTransport(
        unavailable
    )
    response = identity["client"].post("/api/v1/auth/login", follow_redirects=False)
    assert response.status_code == 503
    assert response.json() == {"error": {"code": "identity_unavailable"}}
    assert "synthetic-private" not in response.text + str(response.headers)


def test_login_state_works_on_another_api_process(identity: dict[str, Any]) -> None:
    params, cookie = start(identity)
    second = create_app(identity["config"])
    second.state.oauth.identity.client_kwargs["transport"] = httpx.ASGITransport(
        app=identity["provider"].app
    )
    try:
        with TestClient(second, base_url=identity["config"].origin) as client:
            client.cookies.set("fieldnotes_session", cookie)
            code = identity["provider"].issue(params)
            assert (
                client.get(
                    "/api/v1/auth/callback",
                    params={"code": code, "state": params["state"]},
                    follow_redirects=False,
                )
                .headers["location"]
                .endswith("/library")
            )
            assert client.get("/api/v1/me").json()["id"] == identity["user"]
    finally:
        second.state.engine.dispose()
