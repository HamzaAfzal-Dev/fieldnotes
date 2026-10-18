"""Opt-in bounded repair and explicit single recovery lineage."""

from alembic import op

revision = "0016"
down_revision = "0015"


def upgrade() -> None:
    op.execute("""
      ALTER TABLE answer_runs
        ADD COLUMN allow_repair boolean NOT NULL DEFAULT false,
        ADD COLUMN attempts integer NOT NULL DEFAULT 0,
        ADD COLUMN repair_code varchar,
        ADD COLUMN retry_of varchar,
        ADD CONSTRAINT fk_answer_recovery FOREIGN KEY (workspace_id,retry_of)
          REFERENCES answer_runs(workspace_id,id),
        ADD CONSTRAINT uq_answer_recovery UNIQUE (workspace_id,actor_id,retry_of),
        ADD CONSTRAINT ck_answer_attempts CHECK
          (attempts >= 0 AND attempts <= 2 AND (allow_repair OR attempts <= 1));
    """)
    op.execute("""
      ALTER TABLE answer_runs ADD COLUMN repair_reserve integer NOT NULL DEFAULT 0,
        ADD CONSTRAINT ck_repair_reserve CHECK
          (repair_reserve >= 0 AND repair_reserve <= reserved_units);
      CREATE FUNCTION public.clear_terminal_repair_reserve() RETURNS trigger
      LANGUAGE plpgsql SET search_path=pg_catalog AS $$
      BEGIN
        IF NEW.status NOT IN ('queued','running') THEN NEW.repair_reserve=0; END IF;
        RETURN NEW;
      END $$;
      CREATE TRIGGER clear_terminal_repair_reserve BEFORE UPDATE ON answer_runs
        FOR EACH ROW EXECUTE FUNCTION public.clear_terminal_repair_reserve();
      CREATE OR REPLACE FUNCTION public.invalidate_endpoint_answers() RETURNS trigger
      LANGUAGE plpgsql SET search_path=pg_catalog AS $$
      BEGIN
        IF OLD.deleted_at IS NULL AND NEW.deleted_at IS NOT NULL THEN
          UPDATE public.answer_runs SET status='stale', question='', evidence_refs='[]',
            used_units=used_units + CASE WHEN status='running' THEN reserved_units -
              CASE WHEN attempts <= 1 THEN repair_reserve ELSE 0 END ELSE 0 END,
            output=NULL, error_code='evidence_unavailable', reserved_units=0,
            lease_token=NULL, lease_until=NULL, completed_at=clock_timestamp()
          WHERE workspace_id=OLD.workspace_id AND evidence_refs @>
            jsonb_build_array(jsonb_build_object('target_type',TG_ARGV[0],'target_id',OLD.id));
        END IF;
        RETURN NEW;
      END $$;
      CREATE OR REPLACE FUNCTION public.invalidate_member_answers() RETURNS trigger
      LANGUAGE plpgsql SET search_path=pg_catalog AS $$
      BEGIN
        IF TG_OP='DELETE' OR NEW.status <> 'active' THEN
          UPDATE public.answer_runs SET status='stale', question='', evidence_refs='[]',
            used_units=used_units + CASE WHEN status='running' THEN reserved_units -
              CASE WHEN attempts <= 1 THEN repair_reserve ELSE 0 END ELSE 0 END,
            output=NULL, error_code='access_revoked', reserved_units=0,
            lease_token=NULL, lease_until=NULL, completed_at=clock_timestamp()
          WHERE workspace_id=OLD.workspace_id AND actor_id=OLD.user_id;
        END IF;
        RETURN NULL;
      END $$;
      CREATE OR REPLACE FUNCTION public.invalidate_scoped_source_answers() RETURNS trigger
      LANGUAGE plpgsql SET search_path=pg_catalog AS $$
      BEGIN
        IF OLD.deleted_at IS NULL AND NEW.deleted_at IS NOT NULL THEN
          UPDATE public.answer_runs SET status='stale', question='', evidence_refs='[]',
            used_units=used_units + CASE WHEN status='running' THEN reserved_units -
              CASE WHEN attempts <= 1 THEN repair_reserve ELSE 0 END ELSE 0 END,
            output=NULL, error_code='evidence_unavailable', reserved_units=0,
            lease_token=NULL, lease_until=NULL, completed_at=clock_timestamp()
          WHERE workspace_id=OLD.workspace_id AND retrieval->'source_ids' ? OLD.id;
        END IF;
        RETURN NEW;
      END $$;
    """)


def downgrade() -> None:
    raise RuntimeError("Use forward migration; preserve usage and recovery lineage.")
