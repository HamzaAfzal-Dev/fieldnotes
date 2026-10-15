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
      headers: { 'Content-Type': 'application/json', ...options.headers },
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
  note_id: z.string(),
  status: z.enum(['pending', 'complete']),
  requested_at: z.string(),
  completed_at: z.string().nullable(),
});
