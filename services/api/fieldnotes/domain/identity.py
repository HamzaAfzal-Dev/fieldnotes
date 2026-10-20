"""Provisioned identities, session authority, and one-use OIDC transaction storage."""

import hashlib
import hmac
from datetime import timedelta
from typing import Any

from sqlalchemy import Connection, Engine, delete, insert, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from fieldnotes.domain.access import DomainError
from fieldnotes.persistence.schema import (
    account_erasures,
    auth_states,
    auth_throttles,
    memberships,
    now,
    password_accounts,
    sessions,
    uid,
    users,
    workspace_erasures,
    workspaces,
)

LOGIN_TTL = 600
LOGIN_LIMIT = 10


class LoginStateStore:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    async def set(self, key: str, value: str, timeout: int) -> None:
        with self.engine.begin() as conn:
            conn.execute(delete(auth_states).where(auth_states.c.expires_at <= now()))
            conn.execute(
                insert(auth_states).values(
                    key=key,
                    data=value,
                    expires_at=now() + timedelta(seconds=min(timeout, LOGIN_TTL)),
                )
            )

    async def get(self, key: str) -> str | None:
        # Authlib calls get once, then delete. DELETE RETURNING makes that first
        # read a one-use claim across processes, including replayed signed cookies.
        with self.engine.begin() as conn:
            value = conn.execute(
                delete(auth_states)
                .where(auth_states.c.key == key, auth_states.c.expires_at > now())
                .returning(auth_states.c.data)
            ).scalar_one_or_none()
        return str(value) if value is not None else None

    async def delete(self, key: str) -> None:
        with self.engine.begin() as conn:
            conn.execute(delete(auth_states).where(auth_states.c.key == key))


def admit_login(conn: Connection, peer: str, secret: str, limit: int = LOGIN_LIMIT) -> bool:
    timestamp = now()
    key = hmac.new(secret.encode(), peer.encode(), hashlib.sha256).hexdigest()
    conn.execute(delete(auth_throttles).where(auth_throttles.c.expires_at <= timestamp))
    conn.execute(
        pg_insert(auth_throttles)
        .values(key=key, attempts=0, expires_at=timestamp + timedelta(seconds=LOGIN_TTL))
        .on_conflict_do_nothing()
    )
    row = (
        conn.execute(select(auth_throttles).where(auth_throttles.c.key == key).with_for_update())
        .mappings()
        .one()
    )
    if row["attempts"] >= limit:
        return False
    conn.execute(
        update(auth_throttles)
        .where(auth_throttles.c.key == key)
        .values(attempts=row["attempts"] + 1)
    )
    return True


def establish_session(conn: Connection, user_id: str, old_sid: str | None) -> str:
    # Ordering user -> membership makes sign-in and operator revocation atomic.
    conn.execute(select(users.c.id).where(users.c.id == user_id).with_for_update()).one()
    if conn.scalar(select(account_erasures.c.user_id).where(account_erasures.c.user_id == user_id)):
        raise DomainError(403, "account_erased")
    account_status = conn.scalar(
        select(password_accounts.c.status).where(password_accounts.c.user_id == user_id)
    )
    if account_status == "revoked":
        raise DomainError(403, "account_not_provisioned")
    member = conn.execute(
        select(memberships.c.workspace_id)
        .where(memberships.c.user_id == user_id, memberships.c.status == "active")
        .with_for_update()
    ).first()
    if member is None:
        raise DomainError(403, "account_not_provisioned")
    if old_sid:
        conn.execute(delete(sessions).where(sessions.c.id == old_sid))
    conn.execute(delete(sessions).where(sessions.c.expires_at <= now()))
    sid = uid()
    conn.execute(
        insert(sessions).values(id=sid, user_id=user_id, expires_at=now() + timedelta(hours=8))
    )
    return sid


def provision(
    conn: Connection, issuer: str, subject: str, display_name: str, workspace_name: str
) -> dict[str, Any]:
    if (
        not subject.strip()
        or len(subject) > 255
        or not display_name.strip()
        or not workspace_name.strip()
        or max(len(display_name), len(workspace_name)) > 100
    ):
        raise DomainError(422, "invalid_identity")
    # Serialize first provisioning too; locking an absent row cannot do that.
    conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:identity, 0))"),
        {"identity": issuer + "\n" + subject},
    )
    existing = conn.execute(
        select(users.c.id).where(users.c.issuer == issuer, users.c.subject == subject)
    ).scalar_one_or_none()
    if existing:
        if conn.scalar(
            select(account_erasures.c.user_id).where(account_erasures.c.user_id == existing)
        ):
            raise DomainError(409, "account_erased")
        space = conn.execute(
            select(workspaces.c.id).where(workspaces.c.owner_user_id == existing)
        ).scalar_one()
        return {"user_id": existing, "workspace_id": space, "created": False}
    user_id, workspace_id = uid(), uid()
    conn.execute(
        insert(users).values(
            id=user_id, issuer=issuer, subject=subject, display_name=display_name.strip()
        )
    )
    conn.execute(
        insert(workspaces).values(
            id=workspace_id, owner_user_id=user_id, name=workspace_name.strip()
        )
    )
    conn.execute(insert(memberships).values(workspace_id=workspace_id, user_id=user_id))
    return {"user_id": user_id, "workspace_id": workspace_id, "created": True}


def set_access(conn: Connection, issuer: str, user_id: str, active: bool) -> None:
    found = conn.execute(
        select(users.c.id).where(users.c.id == user_id, users.c.issuer == issuer).with_for_update()
    ).first()
    if not found:
        raise DomainError(404, "not_found")
    if active and (
        conn.scalar(select(account_erasures.c.user_id).where(account_erasures.c.user_id == user_id))
        or conn.scalar(
            select(workspace_erasures.c.workspace_id).where(
                workspace_erasures.c.actor_id == user_id
            )
        )
    ):
        raise DomainError(409, "account_erased")
    conn.execute(
        update(memberships)
        .where(memberships.c.user_id == user_id)
        .values(status="active" if active else "revoked")
    )
    # Restoring access always requires a fresh provider sign-in as well.
    conn.execute(delete(sessions).where(sessions.c.user_id == user_id))
