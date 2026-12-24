import type { ApiErrorBody } from './types'

/** Backend base path — proxied by Vite in development. */
export const API_BASE = '/api/v1'

/** Normalised error for every failed request. */
export class ApiError extends Error {
  readonly code: string
  readonly status: number

  constructor(code: string, message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.code = code
    this.status = status
  }
}

function buildUrl(path: string): string {
  return path.startsWith('/api/') ? path : `${API_BASE}${path}`
}

async function readError(response: Response): Promise<ApiError> {
  let code = 'http_error'
  let message = `Request failed with status ${response.status}`
  try {
    const body = (await response.json()) as Partial<ApiErrorBody>
    if (body && typeof body === 'object' && body.error) {
      code = body.error.code || code
      message = body.error.message || message
    }
  } catch {
    // Non-JSON error body — keep the generic message.
  }
  return new ApiError(code, message, response.status)
}

/**
 * JSON request against `/api/v1`. Errors are thrown as `ApiError` with the
 * contract's `{error:{code,message}}` shape normalised.
 */
export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(buildUrl(path), {
    ...init,
    headers: {
      Accept: 'application/json',
      ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
      ...init?.headers,
    },
  })
  if (!response.ok) throw await readError(response)
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

/** Multipart upload — the file field name is `file` per the contract. */
export async function apiUpload<T>(path: string, file: File): Promise<T> {
  const form = new FormData()
  form.append('file', file)
  const response = await fetch(buildUrl(path), { method: 'POST', body: form })
  if (!response.ok) throw await readError(response)
  return (await response.json()) as T
}

/** Plain-text request (used for the Markdown report export). */
export async function apiText(path: string): Promise<string> {
  const response = await fetch(buildUrl(path), { headers: { Accept: 'text/plain' } })
  if (!response.ok) throw await readError(response)
  return response.text()
}

/** Absolute URL for Server-Sent Events (`EventSource` cannot send headers). */
export function sseUrl(path: string): string {
  return buildUrl(path)
}

/** Extract a human-readable message from any thrown value. */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message
  if (error instanceof Error) return error.message
  return 'Something went wrong'
}

/** Extract the contract error code when available. */
export function errorCode(error: unknown): string | null {
  if (error instanceof ApiError) return error.code
  return null
}
