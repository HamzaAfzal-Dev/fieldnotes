"""Scoped source memberships and authored connections involving sources."""

from alembic import op

revision = "0010"
down_revision = "0009"


def upgrade() -> None:
    for name, label, parent in [
        ("collections", "collection_id", "collections"),
        ("tags", "tag_id", "tags"),
    ]:
        op.execute(f"""
          CREATE TABLE source_{name} (
            workspace_id varchar, source_id varchar, {label} varchar,
            PRIMARY KEY (workspace_id, source_id, {label}),
            FOREIGN KEY (workspace_id, source_id) REFERENCES sources(workspace_id, id)
              ON DELETE CASCADE,
            FOREIGN KEY (workspace_id, {label}) REFERENCES {parent}(workspace_id, id)
              ON DELETE CASCADE
          );
          GRANT SELECT, INSERT, DELETE ON source_{name} TO fieldnotes;
          CREATE TRIGGER guard_source_{name} BEFORE INSERT ON source_{name}
            FOR EACH ROW EXECUTE FUNCTION public.guard_source_artifact();
        """)
    op.execute("""
      CREATE TABLE source_links (
        workspace_id varchar REFERENCES workspaces(id), id varchar,
        from_source_id varchar, from_note_id varchar, to_source_id varchar, to_note_id varchar,
        relation_type varchar NOT NULL, explanation varchar(2000) NOT NULL,
        origin varchar NOT NULL DEFAULT 'authored',
        created_by varchar NOT NULL REFERENCES users(id),
        created_at timestamptz NOT NULL, deleted_at timestamptz,
        PRIMARY KEY (workspace_id, id),
        FOREIGN KEY (workspace_id, from_source_id) REFERENCES sources(workspace_id, id),
        FOREIGN KEY (workspace_id, to_source_id) REFERENCES sources(workspace_id, id),
        FOREIGN KEY (workspace_id, from_note_id) REFERENCES notes(workspace_id, id),
        FOREIGN KEY (workspace_id, to_note_id) REFERENCES notes(workspace_id, id),
        CONSTRAINT ck_source_link_endpoints CHECK (
          num_nonnulls(from_source_id, from_note_id) = 1
          AND num_nonnulls(to_source_id, to_note_id) = 1
          AND (from_source_id IS NOT NULL OR to_source_id IS NOT NULL)),
        CONSTRAINT ck_source_link_distinct CHECK (from_source_id IS NULL
          OR to_source_id IS NULL OR from_source_id <> to_source_id),
        CONSTRAINT ck_source_link_relation CHECK
          (relation_type IN ('supports', 'contrasts', 'extends', 'related')),
        CONSTRAINT ck_source_link_origin CHECK (origin = 'authored'),
        CONSTRAINT ck_source_link_removed CHECK (deleted_at IS NULL OR explanation = '')
      );
      CREATE TABLE source_link_creates (
        workspace_id varchar, actor_id varchar REFERENCES users(id), key varchar(100),
        payload_hash varchar(64) NOT NULL, link_id varchar NOT NULL,
        PRIMARY KEY (workspace_id, actor_id, key),
        FOREIGN KEY (workspace_id, link_id) REFERENCES source_links(workspace_id, id)
      );
      GRANT SELECT, INSERT, UPDATE ON source_links TO fieldnotes;
      GRANT SELECT, INSERT ON source_link_creates TO fieldnotes;
      CREATE FUNCTION public.guard_source_link() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog AS $$
      BEGIN
        IF TG_OP = 'UPDATE' THEN
          IF NEW IS NOT DISTINCT FROM OLD THEN RETURN NEW; END IF;
          IF OLD.deleted_at IS NOT NULL OR NEW.deleted_at IS NULL OR
            (NEW.workspace_id, NEW.id, NEW.from_source_id, NEW.from_note_id,
             NEW.to_source_id, NEW.to_note_id, NEW.relation_type, NEW.origin,
             NEW.created_by, NEW.created_at) IS DISTINCT FROM
            (OLD.workspace_id, OLD.id, OLD.from_source_id, OLD.from_note_id,
             OLD.to_source_id, OLD.to_note_id, OLD.relation_type, OLD.origin,
             OLD.created_by, OLD.created_at)
          THEN RAISE EXCEPTION 'connection identity and removal are immutable'; END IF;
          RETURN NEW;
        END IF;
        IF NEW.from_source_id IS NOT NULL THEN
          PERFORM 1 FROM public.sources WHERE workspace_id=NEW.workspace_id
            AND id=NEW.from_source_id AND deleted_at IS NULL FOR UPDATE;
          IF NOT FOUND THEN RAISE EXCEPTION 'live endpoint required'; END IF;
        END IF;
        IF NEW.to_source_id IS NOT NULL THEN
          PERFORM 1 FROM public.sources WHERE workspace_id=NEW.workspace_id
            AND id=NEW.to_source_id AND deleted_at IS NULL FOR UPDATE;
          IF NOT FOUND THEN RAISE EXCEPTION 'live endpoint required'; END IF;
        END IF;
        IF NEW.from_note_id IS NOT NULL THEN
          PERFORM 1 FROM public.notes WHERE workspace_id=NEW.workspace_id
            AND id=NEW.from_note_id AND deleted_at IS NULL FOR UPDATE;
          IF NOT FOUND THEN RAISE EXCEPTION 'live endpoint required'; END IF;
        END IF;
        IF NEW.to_note_id IS NOT NULL THEN
          PERFORM 1 FROM public.notes WHERE workspace_id=NEW.workspace_id
            AND id=NEW.to_note_id AND deleted_at IS NULL FOR UPDATE;
          IF NOT FOUND THEN RAISE EXCEPTION 'live endpoint required'; END IF;
        END IF;
        RETURN NEW;
      END $$;
      CREATE TRIGGER guard_source_link BEFORE INSERT OR UPDATE ON source_links
        FOR EACH ROW EXECUTE FUNCTION public.guard_source_link();
    """)
    for left, right in [("source", "source"), ("source", "note"), ("note", "source")]:
        op.execute(f"""CREATE UNIQUE INDEX uq_source_link_{left}_{right} ON source_links
          (workspace_id, from_{left}_id, to_{right}_id, relation_type)
          WHERE deleted_at IS NULL;""")


def downgrade() -> None:
    raise RuntimeError("Connection replay protection requires a forward migration.")
