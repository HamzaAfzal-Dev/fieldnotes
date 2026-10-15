"""Synthetic OIDC server for tests only. Ephemeral keys; no real identities/passwords.

Never deploy this fixture. Browser checks bind it to loopback and use fieldnotes_test.
"""

import base64
import hashlib
import html
import secrets
import time
from typing import Any
from urllib.parse import parse_qs, urlencode

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from joserfc import jwt
from joserfc.jwk import RSAKey


class SyntheticOIDC:
    def __init__(
        self,
        issuer: str = "https://identity.test",
        callback: str = "https://fieldnotes.test/api/v1/auth/callback",
    ) -> None:
        self.issuer, self.callback = issuer, callback
        self.key = RSAKey.generate_key(2048, {"kid": "synthetic-signing-key"})
        self.wrong_key = RSAKey.generate_key(2048, {"kid": "synthetic-signing-key"})
        self.codes: dict[str, dict[str, str]] = {}
        self.token_requests = 0
        self.discovery_issuer: str | None = None
        self.app = FastAPI()

        @self.app.get("/.well-known/openid-configuration")
        def discovery() -> dict[str, Any]:
            return {
                "issuer": self.discovery_issuer or issuer,
                "authorization_endpoint": issuer + "/authorize",
                "token_endpoint": issuer + "/token",
                "jwks_uri": issuer + "/jwks",
                "response_types_supported": ["code"],
                "subject_types_supported": ["public"],
                "id_token_signing_alg_values_supported": ["RS256"],
                "code_challenge_methods_supported": ["S256"],
            }

        @self.app.get("/jwks")
        def jwks() -> dict[str, Any]:
            return {"keys": [self.key.as_dict(private=False)]}

        @self.app.get("/authorize")
        def authorize(request: Request) -> HTMLResponse:
            fields = "".join(
                f'<input type="hidden" name="{html.escape(key)}" '
                f'value="{html.escape(value, quote=True)}">'
                for key, value in request.query_params.items()
            )
            return HTMLResponse(
                '<!doctype html><html lang="en"><meta charset="utf-8">'
                "<title>Synthetic identity</title><main><h1>Synthetic identity provider</h1>"
                "<p>Browser tests only. No real account or password.</p>"
                '<form method="post" action="/approve">'
                + fields
                + '<button name="subject" value="synthetic-researcher">'
                "Continue as synthetic researcher</button>"
                '<button name="subject" value="unprovisioned">'
                "Continue as unprovisioned identity</button>"
                '<button name="subject" value="deny">Cancel sign-in</button></form></main></html>'
            )

        @self.app.post("/approve")
        async def approve(request: Request) -> RedirectResponse:
            fields = {
                key: values[0] for key, values in parse_qs((await request.body()).decode()).items()
            }
            if fields["subject"] == "deny":
                return RedirectResponse(
                    callback
                    + "?"
                    + urlencode(
                        {
                            "state": fields["state"],
                            "error": "access_denied",
                            "error_description": "synthetic-private-provider-detail",
                        }
                    ),
                    status_code=303,
                )
            code = self.issue(fields, fields["subject"])
            return RedirectResponse(
                callback + "?" + urlencode({"code": code, "state": fields["state"]}),
                status_code=303,
            )

        @self.app.post("/token")
        async def token(request: Request) -> JSONResponse:
            self.token_requests += 1
            expected = (
                "Basic "
                + base64.b64encode(b"fieldnotes-synthetic:synthetic-client-secret").decode()
            )
            if request.headers.get("authorization") != expected:
                return JSONResponse({"error": "invalid_client"}, status_code=401)
            fields = {
                key: values[0] for key, values in parse_qs((await request.body()).decode()).items()
            }
            grant = self.codes.pop(fields.get("code", ""), None)
            if (
                not grant
                or fields.get("grant_type") != "authorization_code"
                or fields.get("redirect_uri") != self.callback
            ):
                return JSONResponse({"error": "invalid_grant"}, status_code=400)
            challenge = (
                base64.urlsafe_b64encode(
                    hashlib.sha256(fields.get("code_verifier", "").encode()).digest()
                )
                .decode()
                .rstrip("=")
            )
            if challenge != grant["code_challenge"]:
                return JSONResponse({"error": "invalid_grant"}, status_code=400)
            claims: dict[str, Any] = {
                "iss": issuer,
                "sub": grant["subject"],
                "aud": "fieldnotes-synthetic",
                "iat": int(time.time()),
                "exp": int(time.time()) + 300,
                "nonce": grant["nonce"],
            }
            fault = grant["fault"]
            if fault == "issuer":
                claims["iss"] = "https://untrusted.test"
            if fault == "audience":
                claims["aud"] = "another-client"
            if fault == "nonce":
                claims["nonce"] = "wrong-nonce"
            if fault == "expired":
                claims["exp"] = int(time.time()) - 300
            if fault == "missing_subject":
                claims.pop("sub")
            if fault == "missing_expiry":
                claims.pop("exp")
            if fault == "azp":
                claims.update(aud=["fieldnotes-synthetic", "another-client"], azp="another-client")
            if fault == "provider":
                return JSONResponse(
                    {
                        "error": "invalid_grant",
                        "error_description": "synthetic-private-provider-detail",
                    },
                    status_code=400,
                )
            result = {
                "access_token": "synthetic-access-token-never-store",
                "refresh_token": "synthetic-refresh-token-never-store",
                "token_type": "Bearer",
                "expires_in": 300,
            }
            if fault != "missing_token":
                result["id_token"] = jwt.encode(
                    {"alg": "RS256", "kid": "synthetic-signing-key"},
                    claims,
                    self.wrong_key if fault == "signature" else self.key,
                )
            return JSONResponse(result)

    def issue(
        self, fields: dict[str, str], subject: str = "synthetic-researcher", fault: str = ""
    ) -> str:
        assert fields["redirect_uri"] == self.callback
        assert fields["client_id"] == "fieldnotes-synthetic"
        assert fields["response_type"] == "code"
        assert fields["code_challenge_method"] == "S256"
        assert "openid" in fields["scope"]
        code = secrets.token_urlsafe(24)
        self.codes[code] = {**fields, "subject": subject, "fault": fault}
        return code


app = SyntheticOIDC("http://127.0.0.1:9191", "http://127.0.0.1:5182/api/v1/auth/callback").app
