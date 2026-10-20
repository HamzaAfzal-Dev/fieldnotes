"""Prepare the owner's one-use password setup through local operator access only."""

import hashlib
import os
from pathlib import Path

from cryptography.fernet import Fernet
from sqlalchemy import create_engine, delete, select, text

from fieldnotes.config import Settings
from fieldnotes.domain.accounts import invitation
from fieldnotes.persistence import schema as s


def private_write(path: Path, body: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "wb", closefd=False) as stream:
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
    finally:
        os.close(descriptor)


def prepare_owner(config: Settings, directory: Path) -> Path | None:
    if config.environment != "local" or not config.password_auth_enabled:
        raise ValueError("Owner bootstrap is restricted to the password-protected local deployment")
    engine = create_engine(config.database_url, hide_parameters=True)
    path = directory / "owner-setup-link.txt"
    try:
        with engine.begin() as conn:
            conn.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended('owner-bootstrap',0))")
            )
            if not config.credential_encryption_key_file.exists():
                if conn.scalar(select(s.user_provider_keys.c.user_id).limit(1)):
                    raise ValueError(
                        "Restore the existing credential encryption key before startup"
                    )
                private_write(config.credential_encryption_key_file, Fernet.generate_key() + b"\n")
            if conn.scalar(
                select(s.password_accounts.c.user_id).where(
                    s.password_accounts.c.is_admin.is_(True)
                )
            ):
                path.unlink(missing_ok=True)
                return None
            if path.exists():
                token = path.read_text().strip().split("#token=")[-1]
                pending = conn.scalar(
                    select(s.access_invitations.c.id).where(
                        s.access_invitations.c.token_hash
                        == hashlib.sha256(token.encode()).hexdigest(),
                        s.access_invitations.c.is_bootstrap.is_(True),
                        s.access_invitations.c.expires_at > s.now(),
                        s.access_invitations.c.consumed_at.is_(None),
                        s.access_invitations.c.revoked_at.is_(None),
                    )
                )
                if pending:
                    return path
            if not conn.scalar(select(s.users.c.id).where(s.users.c.id == "local-researcher")):
                raise ValueError("Run the local deployment migration and seed before owner setup")
            result = invitation(
                conn, config.contact_email, None, "local-researcher", bootstrap=True
            )
            private_write(path, (config.origin + "/join#token=" + result["token"] + "\n").encode())
            # End every session admitted through the old password-free local route.
            conn.execute(delete(s.sessions).where(s.sessions.c.user_id == "local-researcher"))
        return path
    finally:
        engine.dispose()


def main() -> None:
    from fieldnotes.local_deployment import DIRECTORY, settings

    path = prepare_owner(settings(), DIRECTORY)
    print(
        "Owner setup link is in .data/local-deployment/owner-setup-link.txt (private; one use)."
        if path
        else "Owner password account is already configured."
    )


if __name__ == "__main__":
    main()
