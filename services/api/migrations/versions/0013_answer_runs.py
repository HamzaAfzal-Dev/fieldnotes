"""Durable bounded answer transport, deletion and revocation invalidation."""

from alembic import op

revision = "0013"
down_revision = "0012"


def upgrade() -> None:
    op.execute("""
      CREATE TABLE answer_runs (
        workspace_id varchar REFERENCES workspaces(id), id varchar,
        actor_id varchar NOT NULL REFERENCES users(id), key varchar(100) NOT NULL,
        payload_hash varchar(64) NOT NULL, question text NOT NULL, evidence_refs jsonb NOT NULL,
        status varchar NOT NULL, provider varchar NOT NULL, prompt_version varchar NOT NULL,
        output jsonb, error_code varchar, reserved_units integer NOT NULL,
        used_units integer NOT NULL DEFAULT 0, lease_token varchar, lease_until timestamptz,
        created_at timestamptz NOT NULL, completed_at timestamptz,
        PRIMARY KEY (workspace_id,id),
        CONSTRAINT uq_answer_create UNIQUE (workspace_id,actor_id,key),
        CONSTRAINT ck_answer_status CHECK (status IN
          ('queued','running','complete','insufficient_evidence','cancelled','failed','stale')),
        CONSTRAINT ck_answer_units CHECK (reserved_units >= 0 AND used_units >= 0),
        CONSTRAINT ck_answer_lease CHECK
          ((status='running' AND lease_token IS NOT NULL AND lease_until IS NOT NULL) OR
           (status<>'running' AND lease_token IS NULL AND lease_until IS NULL))
      );
      CREATE INDEX ix_answer_pending ON answer_runs(created_at)
        WHERE status IN ('queued','running');
      CREATE UNIQUE INDEX uq_answer_active ON answer_runs(workspace_id)
        WHERE status IN ('queued','running');
      GRANT SELECT,INSERT,UPDATE ON answer_runs TO fieldnotes;
      CREATE FUNCTION public.invalidate_endpoint_answers() RETURNS trigger
      LANGUAGE plpgsql SET search_path=pg_catalog AS $$
      BEGIN
        IF OLD.deleted_at IS NULL AND NEW.deleted_at IS NOT NULL THEN
          UPDATE public.answer_runs SET status='stale', question='', evidence_refs='[]',
            used_units=used_units + CASE WHEN status='running' THEN reserved_units ELSE 0 END,
            output=NULL, error_code='evidence_unavailable', reserved_units=0,
            lease_token=NULL, lease_until=NULL, completed_at=clock_timestamp()
          WHERE workspace_id=OLD.workspace_id AND evidence_refs @>
            jsonb_build_array(jsonb_build_object('target_type',TG_ARGV[0],'target_id',OLD.id));
        END IF;
        RETURN NEW;
      END $$;
      CREATE TRIGGER invalidate_note_answers AFTER UPDATE OF deleted_at ON notes
        FOR EACH ROW EXECUTE FUNCTION public.invalidate_endpoint_answers('note');
      CREATE TRIGGER invalidate_source_answers AFTER UPDATE OF deleted_at ON sources
        FOR EACH ROW EXECUTE FUNCTION public.invalidate_endpoint_answers('source');
      CREATE FUNCTION public.invalidate_member_answers() RETURNS trigger
      LANGUAGE plpgsql SET search_path=pg_catalog AS $$
      BEGIN
        IF TG_OP='DELETE' OR NEW.status <> 'active' THEN
          UPDATE public.answer_runs SET status='stale', question='', evidence_refs='[]',
            used_units=used_units + CASE WHEN status='running' THEN reserved_units ELSE 0 END,
            output=NULL, error_code='access_revoked', reserved_units=0,
            lease_token=NULL, lease_until=NULL, completed_at=clock_timestamp()
          WHERE workspace_id=OLD.workspace_id AND actor_id=OLD.user_id;
        END IF;
        RETURN NULL;
      END $$;
      CREATE TRIGGER invalidate_member_answers AFTER UPDATE OF status OR DELETE ON memberships
        FOR EACH ROW EXECUTE FUNCTION public.invalidate_member_answers();
    """)


def downgrade() -> None:
    raise RuntimeError("Use forward migration; answer provenance and replay keys must survive.")
