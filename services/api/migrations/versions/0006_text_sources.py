"""Private text originals, immutable reader generations, and fenced durable jobs."""

from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    op.execute("""
    CREATE TABLE sources (
      workspace_id varchar REFERENCES workspaces(id), id varchar,
      title varchar(300) NOT NULL, kind varchar NOT NULL, metadata_revision varchar NOT NULL,
      current_revision_id varchar, active_generation_id varchar,
      processing_state varchar NOT NULL, created_at timestamptz NOT NULL,
      updated_at timestamptz NOT NULL, deleted_at timestamptz,
      PRIMARY KEY (workspace_id, id),
      CONSTRAINT ck_source_kind CHECK (kind IN ('text', 'markdown')),
      CONSTRAINT ck_source_state CHECK (processing_state IN ('queued', 'extracting',
        'readable_pending_index', 'failed', 'retry_wait', 'cancelled', 'deleted')),
      CONSTRAINT ck_source_lifecycle CHECK ((deleted_at IS NULL AND current_revision_id IS
        NOT NULL) OR (deleted_at IS NOT NULL AND current_revision_id IS NULL AND
        active_generation_id IS NULL AND title = '' AND processing_state = 'deleted'))
    );
    CREATE TABLE source_revisions (
      workspace_id varchar, source_id varchar, id varchar, original_blob_id varchar NOT NULL,
      original_sha256 varchar(64) NOT NULL, byte_count integer NOT NULL,
      filename varchar(255) NOT NULL, media_type varchar NOT NULL,
      created_by varchar NOT NULL REFERENCES users(id), captured_at timestamptz NOT NULL,
      PRIMARY KEY (workspace_id, source_id, id),
      FOREIGN KEY (workspace_id, source_id) REFERENCES sources(workspace_id, id),
      CONSTRAINT uq_source_original UNIQUE (workspace_id, original_blob_id),
      CONSTRAINT ck_source_bytes CHECK (byte_count > 0 AND byte_count <= 26214400)
    );
    CREATE TABLE source_generations (
      workspace_id varchar, source_id varchar, id varchar, revision_id varchar NOT NULL,
      pipeline_version varchar NOT NULL, normalization_version varchar NOT NULL,
      canonical_text text NOT NULL, canonical_sha256 varchar(64) NOT NULL,
      canonical_length integer NOT NULL, published_at timestamptz NOT NULL,
      PRIMARY KEY (workspace_id, source_id, id),
      FOREIGN KEY (workspace_id, source_id, revision_id) REFERENCES
        source_revisions(workspace_id, source_id, id),
      CONSTRAINT uq_source_generation UNIQUE (workspace_id, source_id, revision_id,
        pipeline_version),
      CONSTRAINT ck_canonical_length CHECK (canonical_length = char_length(canonical_text)
        AND canonical_length <= 2000000)
    );
    ALTER TABLE sources ADD CONSTRAINT fk_source_revision FOREIGN KEY (workspace_id, id,
      current_revision_id) REFERENCES source_revisions(workspace_id, source_id, id)
      DEFERRABLE INITIALLY DEFERRED;
    ALTER TABLE sources ADD CONSTRAINT fk_source_generation FOREIGN KEY (workspace_id, id,
      active_generation_id) REFERENCES source_generations(workspace_id, source_id, id)
      DEFERRABLE INITIALLY DEFERRED;
    CREATE TABLE source_jobs (
      workspace_id varchar, id varchar, source_id varchar NOT NULL, revision_id varchar,
      cutoff_revision_id varchar NOT NULL, actor_id varchar NOT NULL REFERENCES users(id),
      kind varchar NOT NULL, status varchar NOT NULL, attempt_count integer NOT NULL DEFAULT 0,
      lease_token varchar, lease_expires_at timestamptz, next_attempt_at timestamptz NOT NULL,
      error_code varchar, created_at timestamptz NOT NULL, completed_at timestamptz,
      PRIMARY KEY (workspace_id, id),
      FOREIGN KEY (workspace_id, source_id) REFERENCES sources(workspace_id, id),
      FOREIGN KEY (workspace_id, source_id, revision_id) REFERENCES
        source_revisions(workspace_id, source_id, id),
      CONSTRAINT uq_source_job UNIQUE (workspace_id, source_id, kind),
      CONSTRAINT ck_source_job_kind CHECK (kind IN ('ingest', 'cleanup')),
      CONSTRAINT ck_source_job_status CHECK (status IN ('queued', 'running', 'retry_wait',
        'succeeded', 'failed', 'cancelled')),
      CONSTRAINT ck_source_job_lease CHECK ((status = 'running' AND lease_token IS NOT
        NULL AND lease_expires_at IS NOT NULL) OR (status <> 'running' AND lease_token IS
        NULL AND lease_expires_at IS NULL))
    );
    CREATE INDEX ix_source_job_pending ON source_jobs(next_attempt_at, id) WHERE status IN
      ('queued', 'running', 'retry_wait');
    CREATE TABLE source_imports (
      workspace_id varchar, actor_id varchar REFERENCES users(id), key varchar(100),
      payload_hash varchar(64) NOT NULL, source_id varchar NOT NULL,
      PRIMARY KEY (workspace_id, actor_id, key),
      FOREIGN KEY (workspace_id, source_id) REFERENCES sources(workspace_id, id)
    );
    GRANT SELECT, INSERT, UPDATE, DELETE ON sources, source_revisions, source_generations,
      source_jobs, source_imports TO fieldnotes;
    REVOKE UPDATE, DELETE ON source_revisions, source_generations FROM fieldnotes;
    CREATE FUNCTION public.guard_deleted_source() RETURNS trigger
      LANGUAGE plpgsql SET search_path = pg_catalog AS $$
      BEGIN
        IF OLD.deleted_at IS NOT NULL AND NEW IS DISTINCT FROM OLD THEN
          RAISE EXCEPTION 'deleted source is immutable';
        END IF;
        RETURN NEW;
      END $$;
    CREATE TRIGGER guard_deleted_source BEFORE UPDATE ON public.sources FOR EACH ROW EXECUTE
      FUNCTION public.guard_deleted_source();
    CREATE FUNCTION public.guard_source_artifact() RETURNS trigger
      LANGUAGE plpgsql SET search_path = pg_catalog AS $$
      BEGIN
        PERFORM 1 FROM public.sources WHERE workspace_id = NEW.workspace_id AND id =
          NEW.source_id AND deleted_at IS NULL FOR UPDATE;
        IF NOT FOUND THEN RAISE EXCEPTION 'active source required'; END IF;
        RETURN NEW;
      END $$;
    CREATE TRIGGER guard_source_revision BEFORE INSERT ON public.source_revisions FOR EACH
      ROW EXECUTE FUNCTION public.guard_source_artifact();
    CREATE TRIGGER guard_source_generation BEFORE INSERT ON public.source_generations FOR
      EACH ROW EXECUTE FUNCTION public.guard_source_artifact();
    CREATE FUNCTION public.finish_source_cleanup(space text, job_id text, token text)
      RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
      DECLARE target text;
      BEGIN
        PERFORM 1 FROM public.workspaces WHERE id = space FOR UPDATE;
        SELECT j.source_id INTO target FROM public.source_jobs j JOIN public.sources s
          ON s.workspace_id = j.workspace_id AND s.id = j.source_id
          WHERE j.workspace_id = space AND j.id = job_id AND j.kind = 'cleanup'
            AND j.status = 'running' AND j.lease_token = token
            AND j.lease_expires_at > clock_timestamp() AND s.deleted_at IS NOT NULL
          FOR UPDATE OF s, j;
        IF target IS NULL THEN RETURN false; END IF;
        UPDATE public.source_jobs SET revision_id = NULL WHERE workspace_id = space AND
          source_id = target;
        DELETE FROM public.source_generations WHERE workspace_id = space AND source_id = target;
        DELETE FROM public.source_revisions WHERE workspace_id = space AND source_id = target;
        UPDATE public.source_jobs SET status = 'succeeded', completed_at = clock_timestamp(),
          lease_token = NULL, lease_expires_at = NULL, error_code = NULL
          WHERE workspace_id = space AND id = job_id;
        RETURN true;
      END $$;
    REVOKE ALL ON FUNCTION public.finish_source_cleanup(text, text, text) FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION public.finish_source_cleanup(text, text, text) TO fieldnotes;
    """)


def downgrade() -> None:
    raise RuntimeError("Source erasure is irreversible; use a compatible forward migration.")
