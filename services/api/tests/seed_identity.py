"""Fixed synthetic browser identity in the dedicated test DB; no configurable target."""

from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import insert

from fieldnotes.persistence.schema import memberships, users, workspaces


def main() -> None:
    engine = create_engine(
        "postgresql+psycopg://postgres:local-migration-only@127.0.0.1:55432/fieldnotes_test",
        hide_parameters=True,
    )
    with engine.begin() as conn:
        conn.execute(
            insert(users)
            .values(
                id="oidc-researcher",
                issuer="http://127.0.0.1:9191",
                subject="synthetic-researcher",
                display_name="Synthetic OIDC researcher",
            )
            .on_conflict_do_nothing()
        )
        conn.execute(
            insert(workspaces)
            .values(
                id="oidc-workspace",
                owner_user_id="oidc-researcher",
                name="Synthetic identity workspace",
            )
            .on_conflict_do_nothing()
        )
        conn.execute(
            insert(memberships)
            .values(workspace_id="oidc-workspace", user_id="oidc-researcher")
            .on_conflict_do_update(
                index_elements=["workspace_id", "user_id"], set_={"status": "active"}
            )
        )
    engine.dispose()


if __name__ == "__main__":
    main()
