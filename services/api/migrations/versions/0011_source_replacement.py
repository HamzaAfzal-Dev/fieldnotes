"""Immutable replacements, repeat extraction jobs, and operation replay guards."""

from alembic import op

revision = "0011"
down_revision = "0010"


def upgrade() -> None:
    op.execute("""
    ALTER TABLE source_generations DROP CONSTRAINT uq_source_generation;
    ALTER TABLE source_jobs DROP CONSTRAINT uq_source_job;
    ALTER TABLE source_jobs ADD CONSTRAINT uq_source_job_identity UNIQUE
      (workspace_id, source_id, id);
    CREATE UNIQUE INDEX uq_source_cleanup_job ON source_jobs(workspace_id, source_id)
      WHERE kind = 'cleanup';
    ALTER TABLE sources ADD COLUMN current_job_id varchar;
    UPDATE sources s SET current_job_id = j.id FROM source_jobs j
      WHERE j.workspace_id = s.workspace_id AND j.source_id = s.id AND j.kind = 'ingest'
      AND s.deleted_at IS NULL;
    ALTER TABLE sources ADD CONSTRAINT fk_source_current_job FOREIGN KEY
      (workspace_id, id, current_job_id) REFERENCES source_jobs(workspace_id, source_id, id)
      DEFERRABLE INITIALLY DEFERRED;
    CREATE TABLE source_changes (
      workspace_id varchar, actor_id varchar REFERENCES users(id), key varchar(100),
      payload_hash varchar(64) NOT NULL, source_id varchar NOT NULL,
      PRIMARY KEY (workspace_id, actor_id, key),
      FOREIGN KEY (workspace_id, source_id) REFERENCES sources(workspace_id, id));
    GRANT SELECT, INSERT ON source_changes TO fieldnotes;
    """)


def downgrade() -> None:
    raise RuntimeError("Retained source history requires a forward migration.")
