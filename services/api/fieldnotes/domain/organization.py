import unicodedata
from typing import Any, Literal

from sqlalchemy import Connection, Table, delete, func, insert, select, update

from fieldnotes.domain.access import DomainError, authorize
from fieldnotes.persistence.schema import (
    collections,
    note_collections,
    note_tags,
    notes,
    tags,
    uid,
    workspaces,
)

Kind = Literal["collections", "tags"]


def tables(kind: Kind) -> tuple[Table, Table, str]:
    return (
        (collections, note_collections, "collection_id")
        if kind == "collections"
        else (
            tags,
            note_tags,
            "tag_id",
        )
    )


def lock_workspace(conn: Connection, actor: str, workspace: str) -> None:
    authorize(conn, actor, workspace)
    # One lock order for organization writes, including assignment versus removal races.
    conn.execute(
        select(workspaces.c.id).where(workspaces.c.id == workspace).with_for_update()
    ).one()


def check_revision(actual: str, expected: str | None) -> None:
    if expected is None:
        raise DomainError(428, "revision_required")
    if expected != f'"{actual}"':
        raise DomainError(412, "revision_conflict")


def get_label(conn: Connection, workspace: str, kind: Kind, label_id: str) -> dict[str, Any]:
    table, _, _ = tables(kind)
    row = (
        conn.execute(
            select(table.c.id, table.c.name, table.c.revision_id).where(
                table.c.workspace_id == workspace,
                table.c.id == label_id,
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        raise DomainError(404, "not_found")
    return dict(row)


def write_label(
    conn: Connection,
    actor: str,
    workspace: str,
    kind: Kind,
    name: str,
    label_id: str | None = None,
    expected: str | None = None,
) -> dict[str, Any]:
    lock_workspace(conn, actor, workspace)
    table, _, _ = tables(kind)
    if label_id:
        current = get_label(conn, workspace, kind, label_id)
        check_revision(current["revision_id"], expected)
    display = unicodedata.normalize("NFC", " ".join(name.split()))
    normalized = unicodedata.normalize("NFKC", display).casefold()
    if not display or len(display) > 80 or len(normalized) > 500:
        raise DomainError(422, "invalid_name")
    duplicate = conn.execute(
        select(table.c.id).where(
            table.c.workspace_id == workspace,
            table.c.normalized_name == normalized,
        )
    ).scalar_one_or_none()
    if duplicate is not None and duplicate != label_id:
        raise DomainError(409, "name_exists")
    if label_id:
        if current["name"] != display:
            conn.execute(
                update(table)
                .where(table.c.workspace_id == workspace, table.c.id == label_id)
                .values(name=display, normalized_name=normalized, revision_id=uid())
            )
    else:
        count = conn.scalar(
            select(func.count()).select_from(table).where(table.c.workspace_id == workspace)
        )
        if count is not None and count >= 200:
            raise DomainError(409, "organization_limit")
        label_id = uid()
        conn.execute(
            insert(table).values(
                workspace_id=workspace,
                id=label_id,
                name=display,
                normalized_name=normalized,
                revision_id=uid(),
            )
        )
    return get_label(conn, workspace, kind, label_id)


def remove_label(
    conn: Connection, actor: str, workspace: str, kind: Kind, label_id: str, expected: str | None
) -> None:
    lock_workspace(conn, actor, workspace)
    current = get_label(conn, workspace, kind, label_id)
    check_revision(current["revision_id"], expected)
    table, associations, key = tables(kind)
    affected = select(associations.c.note_id).where(
        associations.c.workspace_id == workspace,
        associations.c[key] == label_id,
    )
    conn.execute(
        update(notes)
        .where(notes.c.workspace_id == workspace, notes.c.id.in_(affected))
        .values(metadata_revision=func.gen_random_uuid().cast(notes.c.metadata_revision.type))
    )
    # FK cascade removes memberships only. Accepted note bodies and revisions are untouched.
    conn.execute(delete(table).where(table.c.workspace_id == workspace, table.c.id == label_id))


def read_organization(conn: Connection, workspace: str, note_id: str) -> dict[str, Any]:
    revision = conn.execute(
        select(notes.c.metadata_revision).where(
            notes.c.workspace_id == workspace,
            notes.c.id == note_id,
            notes.c.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    if revision is None:
        raise DomainError(404, "not_found")
    result: dict[str, Any] = {"metadata_revision": revision}
    for kind in ("collections", "tags"):
        field = "collection_ids" if kind == "collections" else "tag_ids"
        _, associations, key = tables(kind)
        result[field] = list(
            conn.scalars(
                select(associations.c[key])
                .where(
                    associations.c.workspace_id == workspace,
                    associations.c.note_id == note_id,
                )
                .order_by(associations.c[key])
            )
        )
    return result


def replace_organization(
    conn: Connection,
    actor: str,
    workspace: str,
    note_id: str,
    collection_ids: list[str],
    tag_ids: list[str],
    expected: str | None,
) -> dict[str, Any]:
    lock_workspace(conn, actor, workspace)
    row = conn.execute(
        select(notes.c.metadata_revision)
        .where(
            notes.c.workspace_id == workspace,
            notes.c.id == note_id,
            notes.c.deleted_at.is_(None),
        )
        .with_for_update()
    ).scalar_one_or_none()
    if row is None:
        raise DomainError(404, "not_found")
    check_revision(row, expected)
    selections: tuple[tuple[Kind, list[str]], ...] = (
        ("collections", collection_ids),
        ("tags", tag_ids),
    )
    for kind, ids in selections:
        table, associations, key = tables(kind)
        if len(ids) != len(set(ids)):
            raise DomainError(422, "duplicate_ids")
        count = conn.scalar(
            select(func.count())
            .select_from(table)
            .where(
                table.c.workspace_id == workspace,
                table.c.id.in_(ids),
            )
        )
        if count != len(ids):
            raise DomainError(404, "not_found")
        conn.execute(
            delete(associations).where(
                associations.c.workspace_id == workspace, associations.c.note_id == note_id
            )
        )
        if ids:
            conn.execute(
                insert(associations),
                [
                    {"workspace_id": workspace, "note_id": note_id, key: label_id}
                    for label_id in ids
                ],
            )
    conn.execute(
        update(notes)
        .where(notes.c.workspace_id == workspace, notes.c.id == note_id)
        .values(metadata_revision=uid())
    )
    return read_organization(conn, workspace, note_id)
