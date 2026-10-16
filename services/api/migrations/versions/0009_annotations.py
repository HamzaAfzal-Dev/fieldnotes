"""Pinned source annotations, revision-protected commentary and note references."""

from alembic import op

revision = "0009"
down_revision = "0008"


def upgrade() -> None:
    op.execute("""
      CREATE TABLE annotations (
        workspace_id varchar, id varchar, source_id varchar NOT NULL, generation_id varchar,
        start_char integer, end_char integer, page_number integer,
        exact_quote text NOT NULL, prefix text NOT NULL, suffix text NOT NULL,
        commentary text NOT NULL, note_id varchar, revision_id varchar NOT NULL,
        state varchar NOT NULL, created_by varchar NOT NULL REFERENCES users(id),
        created_at timestamptz NOT NULL, updated_at timestamptz NOT NULL,
        PRIMARY KEY (workspace_id, id),
        FOREIGN KEY (workspace_id, source_id) REFERENCES sources(workspace_id, id),
        FOREIGN KEY (workspace_id, source_id, generation_id)
          REFERENCES source_generations(workspace_id, source_id, id),
        FOREIGN KEY (workspace_id, note_id) REFERENCES notes(workspace_id, id),
        CONSTRAINT ck_annotation_state CHECK (state IN ('active', 'removed', 'source_deleted')),
        CONSTRAINT ck_annotation_bounds CHECK (char_length(commentary) <= 5000
          AND char_length(prefix) <= 80 AND char_length(suffix) <= 80),
        CONSTRAINT ck_annotation_content CHECK (
          (state = 'active' AND generation_id IS NOT NULL AND start_char IS NOT NULL
           AND end_char IS NOT NULL AND start_char >= 0 AND end_char > start_char
           AND end_char - start_char = char_length(exact_quote)
           AND char_length(exact_quote) <= 4000)
          OR (state <> 'active' AND generation_id IS NULL AND start_char IS NULL
           AND end_char IS NULL AND page_number IS NULL AND exact_quote = ''
           AND prefix = '' AND suffix = '' AND commentary = ''))
      );
      CREATE INDEX ix_annotation_source ON annotations(workspace_id, source_id, id);
      CREATE INDEX ix_annotation_note ON annotations(workspace_id, note_id, id);
      CREATE TABLE annotation_creates (
        workspace_id varchar, actor_id varchar REFERENCES users(id), key varchar(100),
        payload_hash varchar(64) NOT NULL, annotation_id varchar NOT NULL,
        PRIMARY KEY (workspace_id, actor_id, key),
        FOREIGN KEY (workspace_id, annotation_id) REFERENCES annotations(workspace_id, id)
      );
      GRANT SELECT, INSERT, UPDATE ON annotations TO fieldnotes;
      GRANT SELECT, INSERT ON annotation_creates TO fieldnotes;
      CREATE FUNCTION public.guard_annotation() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog AS $$
      DECLARE actual text;
      BEGIN
        IF TG_OP = 'UPDATE' THEN
          IF (NEW.workspace_id, NEW.id, NEW.source_id, NEW.created_by, NEW.created_at)
             IS DISTINCT FROM (OLD.workspace_id, OLD.id, OLD.source_id,
                               OLD.created_by, OLD.created_at)
          THEN RAISE EXCEPTION 'annotation identity is immutable'; END IF;
          IF OLD.state <> 'active' AND NEW.state = 'active'
          THEN RAISE EXCEPTION 'removed annotation cannot return'; END IF;
          IF NEW.state = 'active' AND
            (NEW.generation_id, NEW.start_char, NEW.end_char, NEW.page_number,
             NEW.exact_quote, NEW.prefix, NEW.suffix) IS DISTINCT FROM
            (OLD.generation_id, OLD.start_char, OLD.end_char, OLD.page_number,
             OLD.exact_quote, OLD.prefix, OLD.suffix)
          THEN RAISE EXCEPTION 'annotation anchor is immutable'; END IF;
        END IF;
        IF NEW.state = 'active' THEN
          SELECT g.canonical_text INTO actual FROM public.source_generations g
            JOIN public.sources s ON s.workspace_id=g.workspace_id AND s.id=g.source_id
            WHERE g.workspace_id=NEW.workspace_id AND g.source_id=NEW.source_id
              AND g.id=NEW.generation_id AND s.deleted_at IS NULL FOR UPDATE OF s;
          IF actual IS NULL OR NEW.end_char > char_length(actual) OR
            substring(actual FROM NEW.start_char+1 FOR NEW.end_char-NEW.start_char)
              <> NEW.exact_quote OR
            substring(actual FROM greatest(0, NEW.start_char-80)+1
              FOR least(80, NEW.start_char)) <> NEW.prefix OR
            substring(actual FROM NEW.end_char+1 FOR 80) <> NEW.suffix
          THEN RAISE EXCEPTION 'exact canonical annotation required'; END IF;
        END IF;
        IF NEW.note_id IS NOT NULL AND NEW.state = 'active' THEN
          PERFORM 1 FROM public.notes WHERE workspace_id=NEW.workspace_id
            AND id=NEW.note_id AND deleted_at IS NULL FOR UPDATE;
          IF NOT FOUND THEN RAISE EXCEPTION 'live note required'; END IF;
        END IF;
        RETURN NEW;
      END $$;
      CREATE TRIGGER guard_annotation BEFORE INSERT OR UPDATE ON annotations
        FOR EACH ROW EXECUTE FUNCTION public.guard_annotation();
    """)


def downgrade() -> None:
    raise RuntimeError("Annotation provenance/replay records require a forward migration.")
