"""Password sign-in, single-use invitations, isolated previews and private user keys."""

import hashlib
import hmac
import json
import re
import secrets
from datetime import timedelta
from threading import BoundedSemaphore
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from pydantic import SecretStr
from sqlalchemy import Connection, Engine, delete, func, insert, select, text, update

from fieldnotes.config import Settings
from fieldnotes.domain.access import DomainError
from fieldnotes.domain.identity import establish_session
from fieldnotes.persistence import schema as s

_HASH_SLOTS = BoundedSemaphore(2)


def email_address(value: str) -> str:
    value = value.strip().lower()
    if len(value) > 254 or not re.fullmatch(
        r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9.-]+\.[a-z]{2,63}", value
    ):
        raise DomainError(422, "invalid_email")
    return value


def password_hash(password: str, salt: bytes | None = None) -> str:
    if not 12 <= len(password) <= 128:
        raise DomainError(422, "password_length")
    if not _HASH_SLOTS.acquire(timeout=2):
        raise DomainError(503, "authentication_busy")
    try:
        salt = secrets.token_bytes(16) if salt is None else salt
        hashed = hashlib.scrypt(
            password.encode(), salt=salt, n=32768, r=8, p=1, maxmem=64 * 1024 * 1024
        )
        return f"scrypt-v1${salt.hex()}${hashed.hex()}"
    finally:
        _HASH_SLOTS.release()


def verify(password: str, encoded: str | None) -> bool:
    # Unknown accounts perform the same expensive operation and return the same error.
    try:
        version, salt, expected = (encoded or "scrypt-v1$" + "00" * 16 + "$" + "00" * 64).split("$")
        if version != "scrypt-v1" or len(salt) != 32 or len(expected) != 128:
            return False
        actual = password_hash(password, bytes.fromhex(salt)).split("$")[2]
        return hmac.compare_digest(actual, expected)
    except (ValueError, DomainError):
        return False


def require_admin(conn: Connection, actor: str) -> Any:
    row = (
        conn.execute(
            select(s.password_accounts)
            .where(
                s.password_accounts.c.user_id == actor,
                s.password_accounts.c.is_admin.is_(True),
                s.password_accounts.c.status == "active",
                ~select(s.account_erasures.c.user_id)
                .where(s.account_erasures.c.user_id == actor)
                .exists(),
            )
            .with_for_update()
        )
        .mappings()
        .first()
    )
    if row is None:
        raise DomainError(403, "owner_required")
    return row


def invitation(
    conn: Connection,
    email: str,
    issuer: str | None,
    target: str | None = None,
    *,
    bootstrap: bool = False,
) -> dict[str, Any]:
    email = email_address(email)
    # Serialize duplicate invitations for the same email, including operator bootstrap.
    conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": "invite:" + email}
    )
    conn.execute(
        update(s.access_invitations)
        .where(
            s.access_invitations.c.email == email,
            s.access_invitations.c.consumed_at.is_(None),
            s.access_invitations.c.revoked_at.is_(None),
        )
        .values(revoked_at=s.now())
    )
    token = secrets.token_urlsafe(32)
    ident = s.uid()
    expires = s.now() + timedelta(days=7)
    conn.execute(
        insert(s.access_invitations).values(
            id=ident,
            email=email,
            issued_by=issuer,
            target_user_id=target,
            is_bootstrap=bootstrap,
            token_hash=hashlib.sha256(token.encode()).hexdigest(),
            created_at=s.now(),
            expires_at=expires,
        )
    )
    return {"id": ident, "email": email, "token": token, "expires_at": expires}


def accept(conn: Connection, token: str, password: str, old_sid: str | None) -> str:
    hashed = password_hash(password)
    row = (
        conn.execute(
            select(s.access_invitations)
            .where(
                s.access_invitations.c.token_hash == hashlib.sha256(token.encode()).hexdigest(),
                s.access_invitations.c.expires_at > s.now(),
                s.access_invitations.c.consumed_at.is_(None),
                s.access_invitations.c.revoked_at.is_(None),
            )
            .with_for_update()
        )
        .mappings()
        .first()
    )
    if row is None:
        raise DomainError(401, "invitation_invalid")
    conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": "account:" + row["email"]},
    )
    existing = (
        conn.execute(select(s.password_accounts).where(s.password_accounts.c.email == row["email"]))
        .mappings()
        .first()
    )
    user = row["target_user_id"] or (existing["user_id"] if existing else s.uid())
    conn.execute(select(s.users.c.id).where(s.users.c.id == user).with_for_update()).first()
    if existing:
        raise DomainError(409, "account_already_active")
    if conn.scalar(
        select(s.account_erasures.c.user_id).where(s.account_erasures.c.user_id == user)
    ):
        raise DomainError(403, "account_erased")
    if not conn.scalar(select(s.users.c.id).where(s.users.c.id == user)):
        conn.execute(
            insert(s.users).values(
                id=user,
                issuer="password",
                subject=row["email"],
                display_name=row["email"].split("@")[0],
            )
        )
        space = s.uid()
        conn.execute(
            insert(s.workspaces).values(id=space, owner_user_id=user, name="My research workspace")
        )
        conn.execute(insert(s.memberships).values(user_id=user, workspace_id=space))
    conn.execute(
        insert(s.password_accounts).values(
            user_id=user, email=row["email"], password_hash=hashed, is_admin=row["is_bootstrap"]
        )
    )
    conn.execute(
        update(s.access_invitations)
        .where(s.access_invitations.c.id == row["id"])
        .values(consumed_at=s.now())
    )
    conn.execute(delete(s.sessions).where(s.sessions.c.user_id == user))
    return establish_session(conn, user, old_sid)


def sign_in(conn: Connection, email: str, password: str, old_sid: str | None) -> str:
    row = (
        conn.execute(
            select(s.password_accounts).where(s.password_accounts.c.email == email.strip().lower())
        )
        .mappings()
        .first()
    )
    if row is not None:
        # Order password verification with password changes and administrator revocation.
        conn.execute(
            select(s.users.c.id).where(s.users.c.id == row["user_id"]).with_for_update()
        ).one()
        row = (
            conn.execute(
                select(s.password_accounts)
                .where(s.password_accounts.c.user_id == row["user_id"])
                .with_for_update()
            )
            .mappings()
            .one()
        )
    if (
        not verify(password, row["password_hash"] if row else None)
        or row is None
        or row["status"] != "active"
    ):
        raise DomainError(401, "invalid_credentials")
    return establish_session(conn, row["user_id"], old_sid)


def inspect_account(conn: Connection, actor: str) -> dict[str, Any]:
    row = (
        conn.execute(select(s.password_accounts).where(s.password_accounts.c.user_id == actor))
        .mappings()
        .first()
    )
    guest = (
        conn.execute(select(s.guest_access).where(s.guest_access.c.user_id == actor))
        .mappings()
        .first()
    )
    key = conn.execute(
        select(s.user_provider_keys.c.updated_at).where(
            s.user_provider_keys.c.user_id == actor, s.user_provider_keys.c.provider == "groq"
        )
    ).first()
    return {
        "email": row["email"] if row else None,
        "admin": bool(row and row["is_admin"]),
        "guest": bool(guest),
        "guest_expires_at": guest["expires_at"] if guest else None,
        "groq_key_configured": bool(key),
        "key_updated_at": key[0] if key else None,
    }


def cipher(config: Settings) -> Fernet:
    try:
        path = config.credential_encryption_key_file
        if not path.is_file() or path.stat().st_mode & 0o077 or path.stat().st_size > 100:
            raise ValueError("private key file required")
        return Fernet(path.read_bytes().strip())
    except (ValueError, OSError):
        raise DomainError(503, "credential_store_unavailable") from None


def scoped_config(conn: Connection, actor: str, config: Settings) -> Settings:
    if not config.password_auth_enabled or config.answer_backend != "groq":
        return config
    row = (
        conn.execute(
            select(s.user_provider_keys).where(
                s.user_provider_keys.c.user_id == actor, s.user_provider_keys.c.provider == "groq"
            )
        )
        .mappings()
        .first()
    )
    secret, revision = "", None
    if row:
        try:
            material = json.loads(cipher(config).decrypt(row["encrypted_key"].encode()))
            if material["user_id"] != actor:
                raise ValueError("binding")
            secret, revision = material["key"], row["revision_id"]
        except (InvalidToken, ValueError, KeyError, TypeError, DomainError):
            # A missing master key disables inference; never falls back to the shared key.
            secret = ""
    return config.model_copy(
        update={"groq_api_key": SecretStr(secret), "groq_credential_revision": revision}
    )


def set_key(conn: Connection, actor: str, config: Settings, key: str | None) -> dict[str, Any]:
    from fieldnotes.domain import answers
    from fieldnotes.domain.organization import lock_workspace

    if key is not None and (
        not key.startswith("gsk_")
        or not 20 <= len(key) <= 256
        or not key.isascii()
        or any(c.isspace() for c in key)
    ):
        raise DomainError(422, "invalid_provider_key")
    # Use existing workspace/run cancellation fences for queued and in-flight work.
    spaces = conn.scalars(
        select(s.workspaces.c.id).where(s.workspaces.c.owner_user_id == actor)
    ).all()
    for space in spaces:
        lock_workspace(conn, actor, space)
        for row in conn.execute(
            select(s.answer_runs)
            .where(
                s.answer_runs.c.workspace_id == space,
                s.answer_runs.c.actor_id == actor,
                s.answer_runs.c.status.in_(answers.ACTIVE),
            )
            .with_for_update()
        ).mappings():
            answers.terminal(conn, dict(row), "cancelled", "provider_key_changed")
    conn.execute(
        delete(s.user_provider_keys).where(
            s.user_provider_keys.c.user_id == actor, s.user_provider_keys.c.provider == "groq"
        )
    )
    if key is not None:
        encrypted = (
            cipher(config).encrypt(json.dumps({"user_id": actor, "key": key}).encode()).decode()
        )
        conn.execute(
            insert(s.user_provider_keys).values(
                user_id=actor,
                provider="groq",
                encrypted_key=encrypted,
                revision_id=s.uid(),
                updated_at=s.now(),
            )
        )
    return inspect_account(conn, actor)


def guest_guard(conn: Connection, actor: str, method: str, path: str) -> None:
    guest = (
        conn.execute(select(s.guest_access).where(s.guest_access.c.user_id == actor))
        .mappings()
        .first()
    )
    if guest is None:
        return
    if guest["expires_at"] <= s.now():
        raise DomainError(401, "guest_expired")
    if method in {"GET", "HEAD"} or path.endswith("/search"):
        return
    if re.fullmatch(r"/api/v1/workspaces/[^/]+/notes(?:/[^/]+)?", path) and method in {
        "POST",
        "PUT",
    }:
        return
    raise DomainError(403, "guest_limited")


def start_guest(conn: Connection, config: Settings, old_sid: str | None) -> str:
    from fieldnotes.domain.notes import write_note
    from fieldnotes.domain.sources import admit_source
    from fieldnotes.providers.blobs import LocalBlobStore

    conn.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('guest-admission', 0))"))
    if (
        conn.scalar(
            select(func.count())
            .select_from(s.guest_access)
            .where(s.guest_access.c.expires_at > s.now())
        )
        or 0
    ) >= 20:
        raise DomainError(429, "guest_capacity")
    user, space = s.uid(), s.uid()
    expires = s.now() + timedelta(minutes=30)
    conn.execute(
        insert(s.users).values(id=user, issuer="guest", subject=user, display_name="Guest reader")
    )
    conn.execute(
        insert(s.workspaces).values(
            id=space, owner_user_id=user, name="Your private preview", ai_enabled=False
        )
    )
    conn.execute(insert(s.memberships).values(user_id=user, workspace_id=space))
    conn.execute(insert(s.guest_access).values(user_id=user, expires_at=expires))
    for title, body in [
        (
            "Start here: your private preview",
            (
                "# Try a reading workflow\n\nThis preview belongs only to this "
                "browser session. It expires after 30 minutes. Read the sample "
                "source, search for lease, and edit these notes or create up to "
                "two more. Imports, AI, exports and account changes require an "
                "invitation. Contact the email on the home page for full access.\n\n"
                "Everything here is fictional; the owner's private library is "
                "never shared."
            ),
        ),
        (
            "Idempotency and ownership",
            (
                "# Two different guarantees\n\nA stable key identifies an intended "
                "action. A lease identifies who may complete it now. Compare the "
                "source, then write your own explanation.\n\nAuthored fictional "
                "preview note."
            ),
        ),
        (
            "A question to return to",
            (
                "# What would stale work change?\n\nIf a paused worker resumes after"
                " its lease expires, what must the publication transaction verify?"
                "\n\nAuthored fictional preview note."
            ),
        ),
    ]:
        write_note(conn, space, user, title, body, key=s.uid())
    source_body = (
        b"Fictional preview source\n\nA worker lease identifies the worker "
        b"currently allowed to finish a job. If a paused worker resumes "
        b"after expiry, the final publication transaction compares the "
        b"lease token and source generation. A stale token cannot publish. "
        b"This fictional example illustrates a boundary; it is not a claim "
        b"about a real incident."
    )
    admit_source(
        conn,
        LocalBlobStore(config.blob_root),
        config,
        user,
        space,
        "A stale worker must not publish",
        "preview.txt",
        "text/plain",
        source_body,
        s.uid(),
    )
    sid = establish_session(conn, user, old_sid)
    conn.execute(update(s.sessions).where(s.sessions.c.id == sid).values(expires_at=expires))
    return sid


def expire_guest(engine: Engine) -> bool:
    from fieldnotes.domain.lifecycle import erase_workspace

    with engine.begin() as conn:
        row = (
            conn.execute(
                select(s.guest_access)
                .where(
                    s.guest_access.c.expires_at <= s.now(),
                    s.guest_access.c.cleanup_requested_at.is_(None),
                )
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            .mappings()
            .first()
        )
        if row is None:
            return False
        actor = row["user_id"]
        for space in conn.execute(
            select(s.workspaces.c.id, s.workspaces.c.name).where(
                s.workspaces.c.owner_user_id == actor
            )
        ):
            erase_workspace(conn, actor, space.id, space.name)
        conn.execute(delete(s.sessions).where(s.sessions.c.user_id == actor))
        conn.execute(update(s.users).where(s.users.c.id == actor).values(display_name=""))
        conn.execute(
            update(s.guest_access)
            .where(s.guest_access.c.user_id == actor)
            .values(cleanup_requested_at=s.now())
        )
        return True
