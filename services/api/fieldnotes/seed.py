"""Idempotent synthetic local fixture; never enabled in a hosted environment."""

from sqlalchemy import create_engine, insert, select

from fieldnotes.config import Settings
from fieldnotes.domain.notes import write_note
from fieldnotes.persistence.schema import memberships, users, workspaces

SAMPLES = [
    (
        "The space between reading and knowing",
        (
            "# The space between reading and knowing\n\nSaving something is not the "
            "same as understanding it. The useful work happens when I return to a "
            "passage and ask what it changes.\n\n## A working practice\n\n- Read with a "
            "question in mind.\n- Keep the source’s words separate from my "
            "interpretation.\n- Leave room for a different conclusion.\n\nAn unfinished "
            "note is an invitation to think again.\n\n---\nSynthetic example · authored "
            "note, not a quotation."
        ),
    ),
    (
        "Designing for a slower kind of attention",
        (
            "# Designing for a slower kind of attention\n\nA research tool should make "
            "returning easy. Quiet surfaces, useful titles, and a dependable place to"
            " write matter more than a busy overview.\n\n## Questions to return to\n\n"
            "What helps a reader pick up a thread after several weeks? How much "
            "context belongs beside a note?\n\nSynthetic example · no external source."
        ),
    ),
    (
        "When a retry becomes a second action",
        (
            "# When a retry becomes a second action\n\nA worker can finish an operation"
            " and crash before acknowledging it. Repeating the delivery must not "
            "create a second published result.\n\nIdempotency identifies the intended "
            "action. A lease identifies who may complete it now. These solve "
            "different problems.\n\nSynthetic example · this is a personal explanation "
            "to verify against evidence."
        ),
    ),
]


def main() -> None:
    settings = Settings()
    if settings.environment != "local":
        raise SystemExit("Synthetic seed is local-only")
    engine = create_engine(settings.database_url, hide_parameters=True)
    with engine.begin() as conn:
        for user, workspace, name in [
            ("local-researcher", "local-workspace", "Personal workspace"),
            ("other-researcher", "other-workspace", "Isolation fixture"),
        ]:
            if not conn.execute(select(users.c.id).where(users.c.id == user)).first():
                conn.execute(
                    insert(users).values(
                        id=user, issuer="local", subject=user, display_name="Local researcher"
                    )
                )
                conn.execute(insert(workspaces).values(id=workspace, owner_user_id=user, name=name))
                conn.execute(insert(memberships).values(workspace_id=workspace, user_id=user))
        for index, (title, body) in enumerate(SAMPLES):
            write_note(
                conn, "local-workspace", "local-researcher", title, body, key=f"sample-{index}"
            )
    print("Synthetic workspaces ready; existing notes preserved.")


if __name__ == "__main__":
    main()
