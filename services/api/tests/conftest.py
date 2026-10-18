import os
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, insert

from fieldnotes.api.main import create_app
from fieldnotes.config import Settings
from fieldnotes.persistence.schema import (
    annotation_creates,
    annotations,
    answer_runs,
    collections,
    creates,
    memberships,
    note_deletions,
    note_links,
    notes,
    now,
    revisions,
    search_snapshots,
    sessions,
    source_changes,
    source_collections,
    source_generations,
    source_imports,
    source_jobs,
    source_link_creates,
    source_links,
    source_revisions,
    source_tags,
    sources,
    tags,
    uid,
    users,
    workspaces,
)


@pytest.fixture
def tenant(tmp_path: Path) -> Iterator[dict[str, Any]]:
    database = os.environ.get(
        "FIELDNOTES_TEST_DATABASE_URL",
        "postgresql+psycopg://fieldnotes:local-app-only@127.0.0.1:55432/fieldnotes_test",
    )
    admin_url = os.environ.get(
        "FIELDNOTES_TEST_ADMIN_URL",
        "postgresql+psycopg://postgres:local-migration-only@127.0.0.1:55432/fieldnotes_test",
    )
    settings = Settings(environment="test", database_url=database, blob_root=tmp_path / "originals")
    app = create_app(settings)
    admin = create_engine(admin_url)
    user_id, workspace_id, other_workspace, other_user, sid = [uid() for _ in range(5)]
    with admin.begin() as conn:
        for user, workspace in [(user_id, workspace_id), (other_user, other_workspace)]:
            conn.execute(
                insert(users).values(id=user, issuer="test", subject=user, display_name="Test")
            )
            conn.execute(insert(workspaces).values(id=workspace, owner_user_id=user, name="Test"))
            conn.execute(insert(memberships).values(workspace_id=workspace, user_id=user))
        conn.execute(
            insert(sessions).values(id=sid, user_id=user_id, expires_at=now() + timedelta(hours=1))
        )
    import base64
    import json

    from itsdangerous import TimestampSigner

    cookie = (
        TimestampSigner(settings.session_secret)
        .sign(base64.b64encode(json.dumps({"sid": sid}).encode()))
        .decode()
    )
    with TestClient(app, headers={"Origin": settings.origin}) as client:
        client.cookies.set("fieldnotes_session", cookie)
        yield {
            "client": client,
            "engine": app.state.engine,
            "admin": admin,
            "workspace": workspace_id,
            "other": other_workspace,
            "user": user_id,
            "other_user": other_user,
            "sid": sid,
            "cookie": cookie,
            "store": app.state.blobstore,
            "settings": settings,
        }
    app.state.engine.dispose()
    with admin.begin() as conn:
        spaces = [workspace_id, other_workspace]
        for table in (
            answer_runs,
            source_link_creates,
            source_links,
            source_collections,
            source_tags,
            annotation_creates,
            annotations,
        ):
            conn.execute(delete(table).where(table.c.workspace_id.in_(spaces)))
        conn.execute(delete(search_snapshots).where(search_snapshots.c.workspace_id.in_(spaces)))
        for table in (
            source_changes,
            source_imports,
            source_jobs,
            source_generations,
            source_revisions,
            sources,
        ):
            conn.execute(delete(table).where(table.c.workspace_id.in_(spaces)))
        conn.execute(delete(note_deletions).where(note_deletions.c.workspace_id.in_(spaces)))
        conn.execute(delete(creates).where(creates.c.workspace_id.in_(spaces)))
        conn.execute(delete(collections).where(collections.c.workspace_id.in_(spaces)))
        conn.execute(delete(tags).where(tags.c.workspace_id.in_(spaces)))
        conn.execute(delete(note_links).where(note_links.c.workspace_id.in_(spaces)))
        conn.execute(delete(revisions).where(revisions.c.workspace_id.in_(spaces)))
        conn.execute(delete(notes).where(notes.c.workspace_id.in_(spaces)))
        conn.execute(delete(memberships).where(memberships.c.workspace_id.in_(spaces)))
        conn.execute(delete(workspaces).where(workspaces.c.id.in_(spaces)))
        conn.execute(delete(sessions).where(sessions.c.user_id.in_([user_id, other_user])))
        conn.execute(delete(users).where(users.c.id.in_([user_id, other_user])))
    admin.dispose()
