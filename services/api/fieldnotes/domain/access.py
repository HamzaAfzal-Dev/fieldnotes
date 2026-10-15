from sqlalchemy import Connection, select

from fieldnotes.persistence.schema import memberships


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
        )
        .with_for_update()
    ).first()
    if not member:
        raise DomainError(404, "not_found")
