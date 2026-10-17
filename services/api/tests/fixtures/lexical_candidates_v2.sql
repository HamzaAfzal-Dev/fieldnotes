-- Frozen pre-optimization oracle; only fixed server identifiers may be formatted.
WITH q AS (SELECT websearch_to_tsquery('simple', :query) AS value),
      eligible AS NOT MATERIALIZED (
        SELECT p.* FROM {parent} p WHERE p.workspace_id=:workspace
          AND p.deleted_at IS NULL {extra}
      ), matched AS (
        SELECT c.id FROM {table} c JOIN eligible p ON p.workspace_id=c.workspace_id
          AND p.id=c.{parent_key} AND p.{pointer}=c.{version_key}, q
        WHERE c.workspace_id=:workspace AND c.chunker_version=:version
          AND c.lexical_vector @@ q.value
        UNION
        SELECT c.id FROM eligible p JOIN {table} c ON p.workspace_id=c.workspace_id
          AND p.id=c.{parent_key} AND p.{pointer}=c.{version_key}, q
        WHERE c.workspace_id=:workspace AND c.chunker_version=:version AND c.ordinal=0
          AND to_tsvector('simple', p.title) @@ q.value
      ), hits AS (
        SELECT c.id, p.id AS parent_id, c.ordinal, c.start_char, c.end_char,
          c.lexical_vector @@ q.value AS body_match,
          ts_rank_cd(setweight(to_tsvector('simple', p.title), 'A') ||
                     setweight(c.lexical_vector, 'B'), q.value, 32) AS rank
        FROM matched m JOIN {table} c ON c.id=m.id AND c.workspace_id=:workspace
          JOIN eligible p ON p.id=c.{parent_key} AND p.workspace_id=c.workspace_id, q
      ), diverse AS (
        SELECT *, row_number() OVER (PARTITION BY parent_id
          ORDER BY body_match DESC, rank DESC, ordinal) AS position FROM hits
      ) SELECT * FROM diverse WHERE position <= 3 ORDER BY rank DESC, parent_id, ordinal LIMIT 601
