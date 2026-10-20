"""Fixed password-browser accounts in fieldnotes_test only; never uses the local library."""

from pathlib import Path

from cryptography.fernet import Fernet
from sqlalchemy import create_engine, delete
from sqlalchemy.dialects.postgresql import insert

from fieldnotes.account_bootstrap import private_write
from fieldnotes.domain.accounts import password_hash
from fieldnotes.persistence import schema as s


def main() -> None:
    root = Path(__file__).resolve().parents[3]
    key = root / ".data/e2e-credential-key"
    if not key.exists():
        private_write(key, Fernet.generate_key())
    engine = create_engine(
        "postgresql+psycopg://postgres:local-migration-only@127.0.0.1:55432/fieldnotes_test",
        hide_parameters=True,
    )
    with engine.begin() as conn:
        for name, admin in [("owner", True), ("member", False)]:
            user = "password-" + name
            space = user + "-workspace"
            conn.execute(delete(s.user_provider_keys).where(s.user_provider_keys.c.user_id == user))
            conn.execute(delete(s.sessions).where(s.sessions.c.user_id == user))
            conn.execute(
                insert(s.users)
                .values(
                    id=user, issuer="password-test", subject=user, display_name="Synthetic " + name
                )
                .on_conflict_do_nothing()
            )
            conn.execute(
                insert(s.workspaces)
                .values(id=space, owner_user_id=user, name="Synthetic " + name + " workspace")
                .on_conflict_do_nothing()
            )
            conn.execute(
                insert(s.memberships)
                .values(user_id=user, workspace_id=space)
                .on_conflict_do_update(
                    index_elements=["workspace_id", "user_id"], set_={"status": "active"}
                )
            )
            values = {
                "email": name + "@fieldnotes.example",
                "password_hash": password_hash("Synthetic browser passphrase 42"),
                "is_admin": admin,
                "status": "active",
            }
            conn.execute(
                insert(s.password_accounts)
                .values(user_id=user, **values)
                .on_conflict_do_update(index_elements=["user_id"], set_=values)
            )
    engine.dispose()


if __name__ == "__main__":
    main()
