"""Profile-isolated, resumable local vectors and stable search mode metadata."""

from alembic import op

revision = "0012"
down_revision = "0011"


def upgrade() -> None:
    op.execute("""
      CREATE TABLE embedding_profiles (
        id varchar(64) PRIMARY KEY, descriptor jsonb NOT NULL, created_at timestamptz NOT NULL
      );
      GRANT SELECT, INSERT ON embedding_profiles TO fieldnotes;
      ALTER TABLE search_snapshots ADD COLUMN effective_mode varchar NOT NULL DEFAULT 'keyword';
      ALTER TABLE search_snapshots ADD COLUMN degraded_reason varchar;
      ALTER TABLE search_snapshots ADD COLUMN embedding_profile_id varchar(64);
    """)
    for kind in ["source", "note"]:
        op.execute(f"""
          CREATE TABLE {kind}_embeddings (
            workspace_id varchar, chunk_id varchar,
            profile_id varchar(64) REFERENCES embedding_profiles(id),
            input_sha256 varchar(64) NOT NULL, vector vector(384),
            attempts integer NOT NULL DEFAULT 0, lease_token varchar, lease_until timestamptz,
            next_attempt_at timestamptz NOT NULL,
            PRIMARY KEY (workspace_id, chunk_id, profile_id),
            FOREIGN KEY (workspace_id, chunk_id) REFERENCES {kind}_chunks(workspace_id, id)
              ON DELETE CASCADE,
            CONSTRAINT ck_{kind}_embedding_attempts CHECK (attempts BETWEEN 0 AND 3)
          );
          GRANT SELECT, INSERT, UPDATE ON {kind}_embeddings TO fieldnotes;
          CREATE FUNCTION public.guard_{kind}_embedding() RETURNS trigger LANGUAGE plpgsql
            SET search_path = pg_catalog AS $$
          BEGIN
            IF TG_OP = 'UPDATE' AND (OLD.vector IS NOT NULL OR
                NEW.workspace_id <> OLD.workspace_id OR NEW.chunk_id <> OLD.chunk_id OR
                NEW.profile_id <> OLD.profile_id OR NEW.input_sha256 <> OLD.input_sha256)
            THEN RAISE EXCEPTION 'immutable embedding identity/result'; END IF;
            IF NOT EXISTS (SELECT 1 FROM public.{kind}_chunks c WHERE
                c.workspace_id=NEW.workspace_id AND c.id=NEW.chunk_id
                AND c.text_sha256=NEW.input_sha256)
            THEN RAISE EXCEPTION 'embedding input mismatch'; END IF;
            RETURN NEW;
          END $$;
          CREATE TRIGGER guard_{kind}_embedding BEFORE INSERT OR UPDATE
            ON {kind}_embeddings FOR EACH ROW EXECUTE FUNCTION public.guard_{kind}_embedding();
        """)


def downgrade() -> None:
    raise RuntimeError("Use a forward migration to preserve immutable evidence.")
