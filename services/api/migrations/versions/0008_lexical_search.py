"""Immutable lexical chunks/readiness and content-free scoped search snapshots."""

from alembic import op

revision = "0008"
down_revision = "0007"


def upgrade() -> None:
    op.execute("""
      ALTER TABLE sources DROP CONSTRAINT ck_source_state;
      ALTER TABLE sources ADD CONSTRAINT ck_source_state CHECK (processing_state IN
        ('queued', 'extracting', 'readable_pending_index', 'ready', 'failed',
         'retry_wait', 'cancelled', 'deleted'));
    """)
    for kind, parent, version, versions in [
        ("source", "source_id", "generation_id", "source_generations"),
        ("note", "note_id", "revision_id", "note_revisions"),
    ]:
        op.execute(f"""
        CREATE TABLE {kind}_lexical_indexes (
          workspace_id varchar, {parent} varchar, {version} varchar, chunker_version varchar,
          chunk_count integer NOT NULL, published_at timestamptz NOT NULL,
          PRIMARY KEY (workspace_id, {parent}, {version}, chunker_version),
          FOREIGN KEY (workspace_id, {parent}, {version}) REFERENCES
            {versions}(workspace_id, {parent}, id) ON DELETE CASCADE,
          CONSTRAINT ck_{kind}_index_count CHECK (chunk_count >= 0)
        );
        CREATE TABLE {kind}_chunks (
          workspace_id varchar, id varchar, {parent} varchar NOT NULL,
          {version} varchar NOT NULL, chunker_version varchar NOT NULL, ordinal integer NOT NULL,
          start_char integer NOT NULL, end_char integer NOT NULL, text text NOT NULL,
          text_sha256 varchar(64) NOT NULL, page_number integer, heading varchar(200),
          token_count_estimate integer NOT NULL,
          lexical_vector tsvector GENERATED ALWAYS AS
            (to_tsvector('simple'::regconfig, text)) STORED,
          PRIMARY KEY (workspace_id, id),
          FOREIGN KEY (workspace_id, {parent}, {version}, chunker_version) REFERENCES
            {kind}_lexical_indexes(workspace_id, {parent}, {version}, chunker_version)
              ON DELETE CASCADE,
          CONSTRAINT uq_{kind}_chunk_ordinal UNIQUE
            (workspace_id, {parent}, {version}, chunker_version, ordinal),
          CONSTRAINT ck_{kind}_chunk_range CHECK (start_char >= 0 AND end_char >= start_char
            AND end_char - start_char = char_length(text) AND char_length(text) <= 4000),
          CONSTRAINT ck_{kind}_chunk_page CHECK
            (page_number IS NULL OR page_number BETWEEN 1 AND 200)
        );
        CREATE INDEX ix_{kind}_chunk_lexical ON {kind}_chunks USING gin(lexical_vector);
        GRANT SELECT, INSERT ON {kind}_lexical_indexes, {kind}_chunks TO fieldnotes;
        CREATE FUNCTION public.guard_{kind}_chunk() RETURNS trigger LANGUAGE plpgsql
          SET search_path = pg_catalog AS $$
        DECLARE actual text;
        BEGIN
          SELECT {"g.canonical_text" if kind == "source" else "g.markdown_body"} INTO actual
          FROM public.{versions} g JOIN public.{"sources" if kind == "source" else "notes"} p
            ON p.workspace_id = g.workspace_id AND p.id = g.{parent}
          WHERE g.workspace_id = NEW.workspace_id AND g.{parent} = NEW.{parent}
            AND g.id = NEW.{version} AND p.deleted_at IS NULL FOR UPDATE OF p;
          IF actual IS NULL OR NEW.end_char > char_length(actual) OR
            substring(actual FROM NEW.start_char + 1 FOR NEW.end_char - NEW.start_char) <> NEW.text
          THEN RAISE EXCEPTION 'canonical range required'; END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER guard_{kind}_chunk BEFORE INSERT ON public.{kind}_chunks
          FOR EACH ROW EXECUTE FUNCTION public.guard_{kind}_chunk();
        """)
    op.execute("""
      CREATE INDEX ix_source_title_lexical ON sources USING gin
        (to_tsvector('simple'::regconfig, title));
      CREATE INDEX ix_note_title_lexical ON notes USING gin
        (to_tsvector('simple'::regconfig, title));
      CREATE TABLE search_snapshots (
        workspace_id varchar REFERENCES workspaces(id), id varchar,
        actor_id varchar NOT NULL REFERENCES users(id), fingerprint varchar(64) NOT NULL,
        entries jsonb NOT NULL, truncated boolean NOT NULL, created_at timestamptz NOT NULL,
        expires_at timestamptz NOT NULL, PRIMARY KEY (workspace_id, id),
        CONSTRAINT ck_search_snapshot_entries CHECK (jsonb_typeof(entries) = 'array'
          AND jsonb_array_length(entries) <= 200)
      );
      CREATE INDEX ix_search_snapshot_expiry ON search_snapshots(expires_at);
      GRANT SELECT, INSERT, DELETE ON search_snapshots TO fieldnotes;
    """)


def downgrade() -> None:
    raise RuntimeError("Published evidence handles must remain stable; use a forward migration.")
