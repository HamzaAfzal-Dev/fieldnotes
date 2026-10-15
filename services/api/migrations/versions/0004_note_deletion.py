"""Durable note tombstones and atomic, narrowly privileged content cleanup."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    op.add_column("notes", sa.Column("deleted_at", sa.DateTime(timezone=True)))
    op.alter_column("notes", "current_revision_id", nullable=True)
    op.create_check_constraint(
        "ck_note_lifecycle",
        "notes",
        "(deleted_at IS NULL AND current_revision_id IS NOT NULL) OR "
        "(deleted_at IS NOT NULL AND current_revision_id IS NULL AND title = '')",
    )
    op.create_table(
        "note_deletions",
        sa.Column("workspace_id", sa.String(), primary_key=True),
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("note_id", sa.String(), nullable=False),
        sa.Column("cutoff_revision_id", sa.String(), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(["workspace_id", "note_id"], ["notes.workspace_id", "notes.id"]),
        sa.UniqueConstraint("workspace_id", "note_id", name="uq_note_deletion"),
    )
    op.execute("GRANT SELECT, INSERT ON note_deletions TO fieldnotes")
    # No API/worker-wide DELETE privilege on immutable revisions. All identifiers are
    # parameters, every object is schema-qualified, and PUBLIC has no execution right.
    op.execute("""
        CREATE FUNCTION public.cleanup_deleted_note(space text, request_id text)
        RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
        DECLARE target text;
        BEGIN
            PERFORM 1 FROM public.workspaces WHERE id = space FOR UPDATE;
            SELECT d.note_id INTO target FROM public.note_deletions d
                JOIN public.notes n ON n.workspace_id = d.workspace_id AND n.id = d.note_id
                WHERE d.workspace_id = space AND d.id = request_id
                  AND d.completed_at IS NULL AND n.deleted_at IS NOT NULL
                FOR UPDATE OF d, n;
            IF target IS NULL THEN RETURN false; END IF;
            DELETE FROM public.note_revisions WHERE workspace_id = space AND note_id = target;
            UPDATE public.note_deletions SET completed_at = clock_timestamp()
                WHERE workspace_id = space AND id = request_id;
            RETURN true;
        END $$;
        REVOKE ALL ON FUNCTION public.cleanup_deleted_note(text, text) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.cleanup_deleted_note(text, text) TO fieldnotes;
    """)
    op.execute("""
        CREATE FUNCTION public.guard_deleted_note() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog AS $$
        BEGIN
            IF OLD.deleted_at IS NOT NULL AND NEW IS DISTINCT FROM OLD THEN
                RAISE EXCEPTION 'deleted note is immutable';
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER guard_deleted_note BEFORE UPDATE ON public.notes
            FOR EACH ROW EXECUTE FUNCTION public.guard_deleted_note();
        CREATE FUNCTION public.guard_deleted_note_revision() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog AS $$
        BEGIN
            PERFORM 1 FROM public.notes WHERE workspace_id = NEW.workspace_id
                AND id = NEW.note_id AND deleted_at IS NULL FOR UPDATE;
            IF NOT FOUND THEN RAISE EXCEPTION 'active note required'; END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER guard_deleted_note_revision BEFORE INSERT ON public.note_revisions
            FOR EACH ROW EXECUTE FUNCTION public.guard_deleted_note_revision();
    """)


def downgrade() -> None:
    # A downgrade cannot restore deleted private content or discard replay protection.
    raise RuntimeError("Note deletion is irreversible; restore a compatible schema instead.")
