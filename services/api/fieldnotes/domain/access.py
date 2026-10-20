from sqlalchemy import Connection, select

from fieldnotes.persistence.schema import account_erasures, memberships, workspace_erasures


class DomainError(Exception):
    def __init__(self, status: int, code: str) -> None:
        self.status = status
        self.code = code


def authorize(conn: Connection, actor: str, workspace: str) -> None:
    # Order domain commits against membership revocation, not a browser-provided principal.
    member = conn.execute(
        select(memberships)
        .where(
            memberships.c.user_id == actor,
            memberships.c.workspace_id == workspace,
            memberships.c.status == "active",
            ~select(workspace_erasures.c.workspace_id)
            .where(workspace_erasures.c.workspace_id == workspace)
            .exists(),
            ~select(account_erasures.c.user_id).where(account_erasures.c.user_id == actor).exists(),
        )
        .with_for_update()
    ).first()
    if not member:
        raise DomainError(404, "not_found")
