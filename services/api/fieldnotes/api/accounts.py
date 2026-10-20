"""Password and invitation boundaries. Secrets are accepted only, never returned."""

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import Engine, delete, select, update

from fieldnotes.config import Settings
from fieldnotes.domain import accounts
from fieldnotes.domain.access import DomainError
from fieldnotes.domain.identity import admit_login
from fieldnotes.domain.lifecycle import recent
from fieldnotes.persistence import schema as s


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=1, max_length=254)
    password: SecretStr = Field(min_length=12, max_length=128)


class Accept(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: SecretStr = Field(min_length=32, max_length=100)
    password: SecretStr = Field(min_length=12, max_length=128)


class Invite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=1, max_length=254)


class Key(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: SecretStr = Field(min_length=20, max_length=256)


class Password(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: SecretStr = Field(min_length=12, max_length=128)
    new_password: SecretStr = Field(min_length=12, max_length=128)


def accounts_router(engine: Engine, config: Settings, actor: Callable[[Request], str]) -> APIRouter:
    router = APIRouter(prefix="/api/v1")

    def enabled() -> None:
        if not config.password_auth_enabled:
            raise DomainError(404, "not_found")

    def throttle(request: Request, bucket: str) -> None:
        peer = request.client.host if request.client else "unknown"
        # Commit admission independently; failed authentication cannot roll the count back.
        with engine.begin() as conn:
            allowed = admit_login(conn, "password:" + peer, config.session_secret, limit=100)
            if bucket:
                allowed = (
                    admit_login(conn, "identity:" + bucket.strip().lower(), config.session_secret)
                    and allowed
                )
        if not allowed:
            raise DomainError(429, "login_rate_limited")

    def sign_in_session(request: Request, sid: str) -> dict[str, str]:
        request.session.clear()
        request.session["sid"] = sid
        return {"status": "authenticated"}

    @router.post("/auth/password")
    def login(request: Request, payload: Login) -> Any:
        enabled()
        throttle(request, payload.email)
        with engine.begin() as conn:
            sid = accounts.sign_in(
                conn, payload.email, payload.password.get_secret_value(), request.session.get("sid")
            )
        return sign_in_session(request, sid)

    @router.post("/auth/accept-invitation")
    def accept(request: Request, payload: Accept) -> Any:
        enabled()
        throttle(request, "")
        with engine.begin() as conn:
            sid = accounts.accept(
                conn,
                payload.token.get_secret_value(),
                payload.password.get_secret_value(),
                request.session.get("sid"),
            )
        return sign_in_session(request, sid)

    @router.post("/auth/guest")
    def guest(request: Request) -> Any:
        enabled()
        throttle(request, "")
        with engine.begin() as conn:
            sid = accounts.start_guest(conn, config, request.session.get("sid"))
        return sign_in_session(request, sid)

    @router.get("/account/access")
    def inspect(request: Request) -> Any:
        enabled()
        with engine.begin() as conn:
            return accounts.inspect_account(conn, actor(request))

    @router.put("/account/groq-key")
    def save_key(request: Request, payload: Key) -> Any:
        enabled()
        with engine.begin() as conn:
            user = actor(request)
            recent(conn, user, request.session.get("sid"))
            return accounts.set_key(conn, user, config, payload.key.get_secret_value())

    @router.delete("/account/groq-key")
    def remove_key(request: Request) -> Any:
        enabled()
        with engine.begin() as conn:
            user = actor(request)
            recent(conn, user, request.session.get("sid"))
            return accounts.set_key(conn, user, config, None)

    @router.put("/account/password")
    def password(request: Request, payload: Password) -> Any:
        enabled()
        user = actor(request)
        throttle(request, user)
        with engine.begin() as conn:
            conn.execute(select(s.users.c.id).where(s.users.c.id == user).with_for_update()).one()
            row = (
                conn.execute(
                    select(s.password_accounts)
                    .where(s.password_accounts.c.user_id == user)
                    .with_for_update()
                )
                .mappings()
                .first()
            )
            if (
                row is None
                or row["status"] != "active"
                or not accounts.verify(
                    payload.current_password.get_secret_value(), row["password_hash"]
                )
            ):
                raise DomainError(401, "invalid_credentials")
            conn.execute(
                update(s.password_accounts)
                .where(s.password_accounts.c.user_id == user)
                .values(
                    password_hash=accounts.password_hash(payload.new_password.get_secret_value())
                )
            )
            conn.execute(
                delete(s.sessions).where(
                    s.sessions.c.user_id == user, s.sessions.c.id != request.session.get("sid")
                )
            )
            conn.execute(
                update(s.sessions)
                .where(s.sessions.c.id == request.session.get("sid"))
                .values(authenticated_at=s.now())
            )
        return {"status": "password_changed"}

    @router.get("/admin/access")
    def listing(request: Request) -> Any:
        enabled()
        with engine.begin() as conn:
            accounts.require_admin(conn, actor(request))
            invites = (
                conn.execute(
                    select(
                        s.access_invitations.c.id,
                        s.access_invitations.c.email,
                        s.access_invitations.c.expires_at,
                        s.access_invitations.c.consumed_at,
                        s.access_invitations.c.revoked_at,
                    )
                    .where(s.access_invitations.c.is_bootstrap.is_(False))
                    .order_by(s.access_invitations.c.created_at.desc())
                    .limit(100)
                )
                .mappings()
                .all()
            )
            members = (
                conn.execute(
                    select(
                        s.password_accounts.c.user_id,
                        s.password_accounts.c.email,
                        s.password_accounts.c.is_admin,
                        s.password_accounts.c.status,
                    )
                    .order_by(s.password_accounts.c.email)
                    .limit(100)
                )
                .mappings()
                .all()
            )
            return {
                "invitations": [dict(row) for row in invites],
                "accounts": [dict(row) for row in members],
            }

    @router.post("/admin/invitations", status_code=201)
    def invite(request: Request, payload: Invite) -> Any:
        enabled()
        with engine.begin() as conn:
            user = actor(request)
            recent(conn, user, request.session.get("sid"))
            accounts.require_admin(conn, user)
            email = accounts.email_address(payload.email)
            existing = (
                conn.execute(
                    select(s.password_accounts).where(s.password_accounts.c.email == email)
                )
                .mappings()
                .first()
            )
            if existing:
                raise DomainError(409, "account_already_active")
            result = accounts.invitation(conn, email, user)
            return {
                "id": result["id"],
                "email": email,
                "expires_at": result["expires_at"],
                "invitation_url": config.origin + "/join#token=" + result["token"],
            }

    @router.delete("/admin/invitations/{invitation_id}", status_code=204)
    def cancel_invitation(request: Request, invitation_id: str) -> Response:
        enabled()
        with engine.begin() as conn:
            user = actor(request)
            recent(conn, user, request.session.get("sid"))
            accounts.require_admin(conn, user)
            conn.execute(
                update(s.access_invitations)
                .where(
                    s.access_invitations.c.id == invitation_id,
                    s.access_invitations.c.is_bootstrap.is_(False),
                    s.access_invitations.c.consumed_at.is_(None),
                )
                .values(revoked_at=s.now())
            )
        return Response(status_code=204)

    @router.delete("/admin/accounts/{user_id}", status_code=204)
    def revoke_account(request: Request, user_id: str) -> Response:
        enabled()
        with engine.begin() as conn:
            admin = actor(request)
            recent(conn, admin, request.session.get("sid"))
            accounts.require_admin(conn, admin)
            if user_id == admin:
                raise DomainError(409, "cannot_revoke_owner")
            conn.execute(
                select(s.users.c.id).where(s.users.c.id == user_id).with_for_update()
            ).first()
            target = (
                conn.execute(
                    select(s.password_accounts)
                    .where(
                        s.password_accounts.c.user_id == user_id,
                        s.password_accounts.c.is_admin.is_(False),
                    )
                    .with_for_update()
                )
                .mappings()
                .first()
            )
            if target is None:
                raise DomainError(404, "not_found")
            conn.execute(
                update(s.password_accounts)
                .where(s.password_accounts.c.user_id == user_id)
                .values(status="revoked")
            )
            conn.execute(
                update(s.memberships)
                .where(s.memberships.c.user_id == user_id)
                .values(status="revoked")
            )
            conn.execute(delete(s.sessions).where(s.sessions.c.user_id == user_id))
            conn.execute(
                delete(s.user_provider_keys).where(s.user_provider_keys.c.user_id == user_id)
            )
        return Response(status_code=204)

    @router.post("/admin/accounts/{user_id}/restore", status_code=204)
    def restore_account(request: Request, user_id: str) -> Response:
        enabled()
        with engine.begin() as conn:
            admin = actor(request)
            recent(conn, admin, request.session.get("sid"))
            accounts.require_admin(conn, admin)
            conn.execute(
                select(s.users.c.id).where(s.users.c.id == user_id).with_for_update()
            ).first()
            target = (
                conn.execute(
                    select(s.password_accounts)
                    .where(
                        s.password_accounts.c.user_id == user_id,
                        s.password_accounts.c.is_admin.is_(False),
                    )
                    .with_for_update()
                )
                .mappings()
                .first()
            )
            if target is None:
                raise DomainError(404, "not_found")
            if target["status"] != "revoked" or conn.scalar(
                select(s.account_erasures.c.user_id).where(s.account_erasures.c.user_id == user_id)
            ):
                raise DomainError(409, "account_restore_unavailable")
            owned = select(s.workspaces.c.id).where(
                s.workspaces.c.owner_user_id == user_id,
                ~select(s.workspace_erasures.c.workspace_id)
                .where(s.workspace_erasures.c.workspace_id == s.workspaces.c.id)
                .exists(),
            )
            conn.execute(
                update(s.memberships)
                .where(s.memberships.c.user_id == user_id, s.memberships.c.workspace_id.in_(owned))
                .values(status="active")
            )
            conn.execute(
                update(s.password_accounts)
                .where(s.password_accounts.c.user_id == user_id)
                .values(status="active")
            )
            # Preserve the original password. Access management never grants impersonation.
        return Response(status_code=204)

    return router
