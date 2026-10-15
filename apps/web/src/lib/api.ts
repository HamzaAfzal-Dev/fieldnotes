import { z } from 'zod';

export const noteSchema = z.object({
  id: z.string(),
  workspace_id: z.string(),
  title: z.string(),
  markdown_body: z.string(),
  revision_id: z.string(),
  revision_number: z.number(),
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
  return schema.parse(await response.json());
}
export const notesPageSchema = z.object({
  items: z.array(noteSchema),
  next_cursor: z.string().nullable(),
  has_more: z.boolean(),
});
