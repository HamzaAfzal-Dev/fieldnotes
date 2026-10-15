"""Reset only the fixed synthetic browser fixtures in the dedicated local test database.

This helper deliberately accepts neither database URLs nor workspace IDs as arguments.
Development data lives in a different database and is never touched.
"""

from sqlalchemy import create_engine, delete

from fieldnotes.persistence.schema import (
    collections,
    creates,
    note_deletions,
    note_links,
    notes,
    revisions,
    sessions,
    tags,
)


def main() -> None:
    engine = create_engine(
        "postgresql+psycopg://postgres:local-migration-only@127.0.0.1:55432/fieldnotes_test",
        hide_parameters=True,
    )
    spaces = ["local-workspace", "other-workspace"]
    with engine.begin() as conn:
        conn.execute(
            delete(sessions).where(
                sessions.c.user_id.in_(["local-researcher", "other-researcher"]),
            )
        )
        for table in (note_deletions, creates, collections, tags, note_links, revisions, notes):
            conn.execute(delete(table).where(table.c.workspace_id.in_(spaces)))
    engine.dispose()
    print("Synthetic browser fixture content reset in fieldnotes_test only.")


if __name__ == "__main__":
    main()
