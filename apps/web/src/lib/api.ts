import { z } from 'zod';

export const noteSchema = z.object({
  id: z.string(),
  workspace_id: z.string(),
  title: z.string(),
  markdown_body: z.string(),
  revision_id: z.string(),
  revision_number: z.number(),
  metadata_revision: z.string(),
  collection_ids: z.array(z.string()),
  tag_ids: z.array(z.string()),
  created_at: z.string(),
  updated_at: z.string(),
});
export type Note = z.infer<typeof noteSchema>;
export const userSchema = z.object({
  id: z.string(),
  display_name: z.string(),
  local: z.boolean(),
  workspaces: z.array(z.object({ id: z.string(), name: z.string() })),
});
export type User = z.infer<typeof userSchema>;
export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
  ) {
    super(code);
  }
}
export async function api<T>(
  path: string,
  schema: z.ZodType<T>,
  options: RequestInit = {},
): Promise<T> {
  let response: Response;
  try {
    response = await fetch('/api/v1' + path, {
      ...options,
      headers: {
        ...(options.body instanceof FormData
          ? {}
          : { 'Content-Type': 'application/json' }),
        ...options.headers,
      },
      credentials: 'same-origin',
    });
  } catch {
    throw new ApiError(0, 'connection_failed');
  }
  if (!response.ok) {
    const error = await response.json().catch(() => null);
    throw new ApiError(response.status, error?.error?.code ?? 'request_failed');
  }
  if (response.status === 204) return schema.parse(undefined);
  return schema.parse(await response.json());
}
export const notesPageSchema = z.object({
  items: z.array(noteSchema),
  next_cursor: z.string().nullable(),
  has_more: z.boolean(),
});

export const labelSchema = z.object({
  id: z.string(),
  name: z.string(),
  revision_id: z.string(),
});
export type Label = z.infer<typeof labelSchema>;
export type OrganizationKind = 'collections' | 'tags';
export const organizationSchema = z.object({
  metadata_revision: z.string(),
  collection_ids: z.array(z.string()),
  tag_ids: z.array(z.string()),
});
export type Organization = z.infer<typeof organizationSchema>;
const labelsPageSchema = z.object({
  items: z.array(labelSchema),
  next_cursor: z.string().nullable(),
  has_more: z.boolean(),
});
export async function loadLabels(
  workspace: string,
  kind: OrganizationKind,
): Promise<Label[]> {
  const items: Label[] = [];
  let cursor: string | null = null;
  do {
    const result: z.infer<typeof labelsPageSchema> = await api(
      `/workspaces/${workspace}/${kind}${cursor ? '?cursor=' + encodeURIComponent(cursor) : ''}`,
      labelsPageSchema,
    );
    items.push(...result.items);
    cursor = result.next_cursor;
    if (items.length > 200)
      throw new Error('Organization list exceeded its limit');
  } while (cursor);
  return items.sort((a, b) => a.name.localeCompare(b.name));
}

export const connectionSchema = z.object({
  id: z.string(),
  from_note_id: z.string(),
  to_note_id: z.string(),
  from_title: z.string(),
  to_title: z.string(),
  relation_type: z.string(),
  explanation: z.string(),
  origin: z.literal('authored'),
  created_at: z.string(),
});
export type Connection = z.infer<typeof connectionSchema>;
export const connectionsPageSchema = z.object({
  items: z.array(connectionSchema),
  next_cursor: z.string().nullable(),
  has_more: z.boolean(),
});
export const connectionCandidatesSchema = z.object({
  items: z.array(z.object({ id: z.string(), title: z.string() })),
  next_cursor: z.string().nullable(),
  has_more: z.boolean(),
});
export const relationCatalogSchema = z.object({
  items: z.array(
    z.object({
      value: z.string(),
      label: z.string(),
      outgoing: z.string(),
      incoming: z.string(),
    }),
  ),
});
export type RelationDescriptor = z.infer<
  typeof relationCatalogSchema
>['items'][number];

export const deletionSchema = z.object({
  id: z.string(),
  note_id: z.string().optional(),
  source_id: z.string().optional(),
  target_type: z.enum(['note', 'source']).default('note'),
  status: z.enum(['pending', 'complete']),
  requested_at: z.string(),
  completed_at: z.string().nullable(),
});

export const sourceSchema = z.object({
  metadata_revision: z.string(),
  id: z.string(),
  title: z.string(),
  kind: z.enum(['text', 'markdown', 'pdf']),
  current_revision_id: z.string(),
  active_generation_id: z.string().nullable(),
  semantic_ready: z.boolean(),
  embedding_profile_id: z.string().nullable(),
  filename: z.string(),
  byte_count: z.number(),
  original_sha256: z.string(),
  captured_at: z.string(),
  job_id: z.string(),
  state_label: z.string(),
  processing: z.boolean(),
  can_retry: z.boolean(),
  error_message: z.string().nullable(),
});
export type Source = z.infer<typeof sourceSchema>;
export const sourcesPageSchema = z.object({
  items: z.array(sourceSchema),
  next_cursor: z.string().nullable(),
  has_more: z.boolean(),
});
export const capabilitiesSchema = z.object({
  formats: z.array(z.string()),
  max_upload_bytes: z.number(),
  description: z.string(),
});
export const sourceGenerationsSchema = z.object({
  items: z.array(
    z.object({
      id: z.string(),
      revision_id: z.string(),
      filename: z.string(),
      published_at: z.string(),
      pipeline_version: z.string(),
    }),
  ),
  next_cursor: z.string().nullable(),
  has_more: z.boolean(),
});
export const sourceTextSchema = z.object({
  filename: z.string(),
  media_type: z.string(),
  original_sha256: z.string(),
  generation_id: z.string(),
  revision_id: z.string(),
  canonical_sha256: z.string(),
  normalization_version: z.string(),
  text: z.string(),
  start_char: z.number(),
  end_char: z.number(),
  total_chars: z.number(),
  has_more: z.boolean(),
  page_number: z.number().nullable(),
  page_start_char: z.number(),
  pages: z.array(
    z.object({
      page: z.number(),
      start_char: z.number(),
      end_char: z.number(),
      empty: z.boolean(),
    }),
  ),
  warnings: z.array(z.string()),
});

export const evidenceSchema = z.object({
  evidence_id: z.string(),
  target_type: z.enum(['source', 'note']),
  target_id: z.string(),
  title: z.string(),
  origin: z.enum(['imported', 'authored']),
  generation_id: z.string().nullable(),
  revision_id: z.string(),
  chunker_version: z.string(),
  text: z.string(),
  text_sha256: z.string(),
  start_char: z.number(),
  end_char: z.number(),
  page_number: z.number().nullable(),
  heading: z.string().nullable(),
  is_current: z.boolean(),
  reader_url: z.string(),
  evidence_url: z.string(),
});
export const searchHitSchema = evidenceSchema.omit({ text: true }).extend({
  excerpt: z.string(),
  excerpt_start_char: z.number(),
  excerpt_end_char: z.number(),
  excerpt_has_more: z.boolean(),
});
export const searchPageSchema = z.object({
  items: z.array(searchHitSchema),
  has_more: z.boolean(),
  next_cursor: z.string().nullable(),
  query_snapshot_id: z.string(),
  effective_mode: z.enum(['keyword', 'semantic', 'hybrid']),
  degraded_reason: z.string().nullable(),
  embedding_profile_id: z.string().nullable(),
  semantic_is_fake: z.boolean(),
  pending_embeddings: z.number(),
  failed_embeddings: z.number(),
  retriever_version: z.string(),
  truncated: z.boolean(),
  pending_sources: z.number(),
  pending_notes: z.number(),
});
export type SearchHit = z.infer<typeof searchHitSchema>;
export type Evidence = z.infer<typeof evidenceSchema>;

export const annotationSchema = z.object({
  id: z.string(),
  state: z.literal('active'),
  source_id: z.string(),
  generation_id: z.string(),
  start_char: z.number(),
  end_char: z.number(),
  page_number: z.number().nullable(),
  exact_quote: z.string(),
  prefix: z.string(),
  suffix: z.string(),
  commentary: z.string(),
  note_id: z.string().nullable(),
  note_title: z.string().nullable(),
  revision_id: z.string(),
  source_title: z.string(),
  reader_url: z.string(),
  is_current: z.boolean(),
  quote_sha256: z.string(),
});
export type Annotation = z.infer<typeof annotationSchema>;
export const annotationPageSchema = z.object({
  items: z.array(
    z.discriminatedUnion('state', [
      annotationSchema,
      z.object({ id: z.string(), state: z.literal('source_deleted') }),
    ]),
  ),
  next_cursor: z.string().nullable(),
  has_more: z.boolean(),
});
export const annotationCandidatesSchema = z.object({
  items: z.array(z.object({ id: z.string(), title: z.string() })),
  next_cursor: z.string().nullable(),
  has_more: z.boolean(),
});

export const sourceLinkSchema = z.object({
  id: z.string(),
  from_kind: z.enum(['source', 'note']),
  from_id: z.string(),
  to_kind: z.enum(['source', 'note']),
  to_id: z.string(),
  from_title: z.string(),
  to_title: z.string(),
  relation_type: z.string(),
  explanation: z.string(),
  origin: z.literal('authored'),
  created_at: z.string(),
});
export type SourceLink = z.infer<typeof sourceLinkSchema>;
export const sourceLinksPageSchema = z.object({
  items: z.array(sourceLinkSchema),
  has_more: z.boolean(),
  next_cursor: z.string().nullable(),
});

export const indexingStatusSchema = z.object({
  embedding_profile_id: z.string().nullable(),
  backend: z.enum(['disabled', 'unavailable', 'local', 'test']),
  documents: z.number().int().nonnegative(),
  ready_documents: z.number().int().nonnegative(),
  waiting_for_keyword: z.number().int().nonnegative(),
  chunks: z.number().int().nonnegative(),
  ready_chunks: z.number().int().nonnegative(),
  pending_chunks: z.number().int().nonnegative(),
  failed_chunks: z.number().int().nonnegative(),
  retryable_chunks: z.number().int().nonnegative(),
});
export const indexingRetrySchema = indexingStatusSchema.extend({
  requeued_chunks: z.number().int().nonnegative(),
});
export type IndexingStatus = z.infer<typeof indexingStatusSchema>;

export const answerRunSchema = z.object({
  id: z.string(),
  question: z.string(),
  status: z.enum([
    'queued',
    'running',
    'complete',
    'insufficient_evidence',
    'cancelled',
    'failed',
    'stale',
  ]),
  provider: z.string(),
  prompt_version: z.string(),
  answer_style: z.enum(['generated', 'evidence_quotes']).default('generated'),
  processing_location: z.enum(['local', 'external']).default('local'),
  is_fake: z.boolean(),
  usage_unit: z.enum(['test_bytes', 'tokens']),
  usage_estimated: z.boolean(),
  input_tokens: z.number().nullable(),
  output_tokens: z.number().nullable(),
  model_name: z.string().nullable(),
  model_digest: z.string().nullable(),
  support_state: z.literal('not_evaluated'),
  allow_repair: z.boolean(),
  attempts: z.number(),
  repair_code: z.string().nullable(),
  retry_of: z.string().nullable(),
  can_recover: z.boolean(),
  retrieval: z
    .object({
      kind: z.enum(['workspace', 'sources']),
      source_ids: z.array(z.string()),
      requested_mode: z.literal('hybrid'),
      effective_mode: z.enum(['keyword', 'hybrid']),
      degraded_reason: z.string().nullable(),
      embedding_profile_id: z.string().nullable(),
      retriever_version: z.string(),
      candidate_count: z.number(),
      limited: z.boolean(),
    })
    .nullable(),
  output: z
    .object({
      status: z.enum(['complete', 'insufficient_evidence']),
      claims: z.array(
        z.object({
          text: z.string(),
          evidence_ids: z.array(z.string()),
          exact_quote: z.string().nullable(),
        }),
      ),
      limitations: z.array(z.string()),
    })
    .nullable(),
  evidence: z.array(evidenceSchema.extend({ citation_id: z.string() })),
  error_code: z.string().nullable(),
  reserved_units: z.number(),
  used_units: z.number(),
  created_at: z.string(),
  completed_at: z.string().nullable(),
});
export type AnswerRun = z.infer<typeof answerRunSchema>;
export const answerHistorySchema = z.object({
  items: z.array(
    answerRunSchema.pick({
      id: true,
      question: true,
      status: true,
      created_at: true,
    }),
  ),
  model_choices: z
    .array(
      z.object({
        provider_id: z.string(),
        model_name: z.string(),
        timeout_seconds: z.number(),
        prompt_version: z.string().optional(),
        answer_style: z
          .enum(['generated', 'evidence_quotes'])
          .default('generated'),
      }),
    )
    .default([]),
  backend: z.enum(['off', 'fake', 'ollama', 'groq']),
  provider_id: z.string().nullable(),
  model_name: z.string().nullable(),
  daily_tokens: z.number(),
  daily_test_bytes: z.number(),
  daily_requests: z.number(),
  daily_request_limit: z.number(),
  daily_units: z.number(),
  daily_unit_limit: z.number(),
  active_runs: z.number(),
  unit: z.string(),
});
