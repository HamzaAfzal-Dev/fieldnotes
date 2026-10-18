"""Persist bounded retrieval provenance and clear it on lifecycle invalidation."""

from alembic import op

revision = "0015"
down_revision = "0014"


def upgrade() -> None:
    op.execute("""
      ALTER TABLE answer_runs ADD COLUMN retrieval jsonb;
      CREATE FUNCTION public.invalidate_scoped_source_answers() RETURNS trigger
      LANGUAGE plpgsql SET search_path=pg_catalog AS $$
      BEGIN
        IF OLD.deleted_at IS NULL AND NEW.deleted_at IS NOT NULL THEN
          UPDATE public.answer_runs SET status='stale', question='', evidence_refs='[]',
            used_units=used_units + CASE WHEN status='running' THEN reserved_units ELSE 0 END,
            output=NULL, error_code='evidence_unavailable', reserved_units=0,
            lease_token=NULL, lease_until=NULL, completed_at=clock_timestamp()
          WHERE workspace_id=OLD.workspace_id AND retrieval->'source_ids' ? OLD.id;
        END IF;
        RETURN NEW;
      END $$;
      CREATE TRIGGER invalidate_scoped_source_answers AFTER UPDATE OF deleted_at ON sources
        FOR EACH ROW EXECUTE FUNCTION public.invalidate_scoped_source_answers();
      CREATE FUNCTION public.clear_stale_answer_retrieval() RETURNS trigger
      LANGUAGE plpgsql SET search_path=pg_catalog AS $$
      BEGIN
        IF NEW.status='stale' THEN NEW.retrieval=NULL; END IF;
        RETURN NEW;
      END $$;
      CREATE TRIGGER clear_stale_answer_retrieval BEFORE UPDATE ON answer_runs
        FOR EACH ROW EXECUTE FUNCTION public.clear_stale_answer_retrieval();
    """)


def downgrade() -> None:
    raise RuntimeError("Use forward migration; preserve stored answer provenance.")
