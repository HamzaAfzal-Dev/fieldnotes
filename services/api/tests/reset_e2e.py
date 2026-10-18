"""Reset only the fixed synthetic browser fixtures in the dedicated local test database.

This helper deliberately accepts neither database URLs nor workspace IDs as arguments.
Development data lives in a different database and is never touched.
"""

import hashlib
import hmac
from pathlib import Path

from sqlalchemy import create_engine, delete

from fieldnotes.persistence.schema import (
    annotation_creates,
    annotations,
    answer_runs,
    auth_throttles,
    collections,
    creates,
    note_deletions,
    note_links,
    notes,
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
)
from fieldnotes.providers.blobs import LocalBlobStore


def main() -> None:
    engine = create_engine(
        "postgresql+psycopg://postgres:local-migration-only@127.0.0.1:55432/fieldnotes_test",
        hide_parameters=True,
    )
    spaces = ["local-workspace", "other-workspace", "oidc-workspace"]
    with engine.begin() as conn:
        key = hmac.new(
            b"synthetic-browser-oidc-session-secret-at-least-32", b"127.0.0.1", hashlib.sha256
        ).hexdigest()
        conn.execute(delete(auth_throttles).where(auth_throttles.c.key == key))
        conn.execute(
            delete(sessions).where(
                sessions.c.user_id.in_(["local-researcher", "other-researcher", "oidc-researcher"]),
            )
        )
        for table in (
            answer_runs,
            source_link_creates,
            source_links,
            source_collections,
            source_tags,
            annotation_creates,
            annotations,
            search_snapshots,
            source_changes,
            source_imports,
            source_jobs,
            source_generations,
            source_revisions,
            sources,
            note_deletions,
            creates,
            collections,
            tags,
            note_links,
            revisions,
            notes,
        ):
            conn.execute(delete(table).where(table.c.workspace_id.in_(spaces)))
    store = LocalBlobStore(Path(__file__).resolve().parents[3] / ".data" / "e2e-source-blobs")
    for space in spaces:
        for blob_id, _ in store.objects(space):
            store.remove(space, blob_id)
    engine.dispose()
    print("Synthetic browser fixture content reset in fieldnotes_test only.")


if __name__ == "__main__":
    main()
