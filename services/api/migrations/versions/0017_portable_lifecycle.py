"""Private expiring archives, recent sign-in, and durable workspace/account erasure."""

import sqlalchemy as sa
from alembic import op

revision = "0017"
down_revision = "0016"


def upgrade() -> None:
    op.add_column(
        "workspaces",
        sa.Column("ai_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.add_column(
        "sessions",
        sa.Column(
            "authenticated_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )
    # Existing sessions have no trustworthy authentication timestamp. Infer their
    # original maximum eight-hour lifetime rather than granting fresh step-up.
    op.execute("UPDATE sessions SET authenticated_at=expires_at - interval '8 hours'")
    op.alter_column("sessions", "authenticated_at", nullable=False, server_default=sa.func.now())
    op.execute("""
CREATE TABLE exports (
	workspace_id VARCHAR NOT NULL,
	id VARCHAR NOT NULL,
	actor_id VARCHAR NOT NULL,
	key VARCHAR(100) NOT NULL,
	status VARCHAR NOT NULL,
	blob_id VARCHAR,
	sha256 VARCHAR(64),
	byte_count INTEGER,
	error_code VARCHAR,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (workspace_id, id),
	CONSTRAINT uq_export_key UNIQUE (workspace_id, actor_id, key),
	FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE CASCADE,
	FOREIGN KEY(actor_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE TABLE workspace_erasures (
	workspace_id VARCHAR NOT NULL,
	actor_id VARCHAR NOT NULL,
	requested_at TIMESTAMP WITH TIME ZONE NOT NULL,
	completed_at TIMESTAMP WITH TIME ZONE,
	PRIMARY KEY (workspace_id),
	FOREIGN KEY(workspace_id) REFERENCES workspaces (id) ON DELETE CASCADE,
	FOREIGN KEY(actor_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE TABLE account_erasures (
	user_id VARCHAR NOT NULL,
	requested_at TIMESTAMP WITH TIME ZONE NOT NULL,
	completed_at TIMESTAMP WITH TIME ZONE,
	PRIMARY KEY (user_id),
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
GRANT SELECT, INSERT, UPDATE, DELETE ON exports, workspace_erasures, account_erasures TO fieldnotes;
    """)
    op.execute("""
      CREATE FUNCTION public.invalidate_private_exports() RETURNS trigger
      LANGUAGE plpgsql SET search_path=pg_catalog AS $$
      BEGIN
        IF TG_ARGV[0]='all' OR (to_jsonb(OLD)->>'deleted_at' IS NULL
          AND to_jsonb(NEW)->>'deleted_at' IS NOT NULL) THEN
          UPDATE public.exports SET status='revoked', error_code='content_changed'
          WHERE workspace_id=OLD.workspace_id AND status IN ('queued','ready');
        END IF;
        RETURN NULL;
      END $$;
      CREATE TRIGGER revoke_note_exports AFTER UPDATE OF deleted_at ON public.notes
        FOR EACH ROW EXECUTE FUNCTION public.invalidate_private_exports('deleted');
      CREATE TRIGGER revoke_source_exports AFTER UPDATE OF deleted_at ON public.sources
        FOR EACH ROW EXECUTE FUNCTION public.invalidate_private_exports('deleted');
      CREATE FUNCTION public.revoke_member_exports() RETURNS trigger
      LANGUAGE plpgsql SET search_path=pg_catalog AS $$
      BEGIN
        IF TG_OP='DELETE' OR NEW.status <> 'active' THEN
          UPDATE public.exports SET status='revoked', error_code='access_revoked'
          WHERE workspace_id=OLD.workspace_id AND actor_id=OLD.user_id
            AND status IN ('queued','ready');
        END IF;
        RETURN NULL;
      END $$;
      CREATE TRIGGER revoke_member_exports AFTER UPDATE OF status OR DELETE ON public.memberships
        FOR EACH ROW EXECUTE FUNCTION public.revoke_member_exports();
      CREATE FUNCTION public.guard_erased_workspace() RETURNS trigger
      LANGUAGE plpgsql SET search_path=pg_catalog AS $$
      BEGIN
        IF EXISTS(SELECT 1 FROM public.workspace_erasures WHERE workspace_id=NEW.workspace_id)
          THEN RAISE EXCEPTION 'workspace erased'; END IF;
        RETURN NEW;
      END $$;
      CREATE FUNCTION public.guard_erased_membership() RETURNS trigger
      LANGUAGE plpgsql SET search_path=pg_catalog AS $$
      BEGIN
        IF NEW.status='active' AND
          (EXISTS(SELECT 1 FROM public.workspace_erasures WHERE workspace_id=NEW.workspace_id)
           OR EXISTS(SELECT 1 FROM public.account_erasures WHERE user_id=NEW.user_id))
          THEN RAISE EXCEPTION 'erased access cannot be restored'; END IF;
        RETURN NEW;
      END $$;
      CREATE TRIGGER guard_erased_membership BEFORE INSERT OR UPDATE ON public.memberships
        FOR EACH ROW EXECUTE FUNCTION public.guard_erased_membership();
    """)
    for table in ("note_links", "source_links"):
        op.execute(f"""CREATE TRIGGER revoke_updated_exports
          AFTER UPDATE OF deleted_at ON public.{table}
          FOR EACH ROW EXECUTE FUNCTION public.invalidate_private_exports('deleted')""")
    for table in ("annotations", "note_links", "source_links", "collections", "tags"):
        op.execute(f"""CREATE TRIGGER revoke_deleted_exports AFTER DELETE ON public.{table}
          FOR EACH ROW EXECUTE FUNCTION public.invalidate_private_exports('all')""")
    op.execute("""CREATE TRIGGER revoke_annotation_exports AFTER UPDATE ON public.annotations
        FOR EACH ROW EXECUTE FUNCTION public.invalidate_private_exports('all')""")
    for table in ("notes", "sources", "collections", "tags", "exports"):
        op.execute(f"""CREATE TRIGGER guard_erased_workspace BEFORE INSERT ON public.{table}
          FOR EACH ROW EXECUTE FUNCTION public.guard_erased_workspace()""")


def downgrade() -> None:
    raise RuntimeError(
        "Forward migration required; preserve erasure and export revocation records."
    )
