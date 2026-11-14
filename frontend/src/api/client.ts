// The ONE place the frontend talks to the network (quality gate, 2026-11-13). Every response is parsed as JSON
// and validated against a zod schema HERE; a wrong shape fails with a clear ApiError naming the URL and the
// exact field, instead of surfacing later as "cannot read properties of undefined" deep inside a component.
// Frontend types are derived from the schemas (z.infer) - see ./schemas.ts.
import { z } from 'zod'

export type ApiErrorKind = 'network' | 'http' | 'json' | 'schema'

export class ApiError extends Error {
  readonly kind: ApiErrorKind
  readonly url: string
  readonly status: number | null
  /** Raw server-provided error code/message when the body carried one (the Python protocol's {ok:false,...}). */
  readonly serverError: string | null
  readonly serverMessage: string | null
  readonly detail: string

  constructor(kind: ApiErrorKind, url: string, detail: string, opts: { status?: number; serverError?: string | null; serverMessage?: string | null } = {}) {
    super(`[${kind}] ${url}: ${detail}`)
    this.name = 'ApiError'
    this.kind = kind
    this.url = url
    this.detail = detail
    this.status = opts.status ?? null
    this.serverError = opts.serverError ?? null
    this.serverMessage = opts.serverMessage ?? null
  }
}

/** Readable list of what is wrong in a schema failure ("tracks.3.name: expected string, received undefined"). */
export function describeZodError(err: z.ZodError, limit = 5): string {
  const lines = err.issues.slice(0, limit).map((i) => `${i.path.join('.') || '(root)'}: ${i.message}`)
  if (err.issues.length > limit) lines.push(`… y ${err.issues.length - limit} más`)
  return lines.join('; ')
}

// Last failure seen by the client, so the error boundary's "copiar detalle" can include it.
let lastApiError: ApiError | null = null
export function getLastApiError(): ApiError | null { return lastApiError }
function remember(err: ApiError): ApiError { lastApiError = err; return err }

const ServerErrorBody = z.looseObject({ error: z.string().nullish(), message: z.string().nullish() })

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'DELETE'
  body?: unknown
  signal?: AbortSignal
  /** Extra request headers (e.g. X-PHA-* for raw file uploads). */
  headers?: Record<string, string>
  /** Raw body (a File/Blob upload); when set, `body` is ignored and no JSON content-type is added. */
  rawBody?: BodyInit
  /** Parse and return the body even on a non-2xx status (when the body matches the schema). Default: throw. */
  acceptHttpError?: boolean
}

/** Low level: one fetch + JSON parse, no schema. Throws ApiError for network/invalid-JSON only. */
export async function apiFetchJson(url: string, opts: RequestOptions = {}): Promise<{ status: number; ok: boolean; json: unknown }> {
  const method = opts.method ?? 'GET'
  let res: Response
  try {
    res = await fetch(url, {
      method,
      headers: opts.rawBody !== undefined ? opts.headers : opts.body === undefined ? opts.headers : { 'Content-Type': 'application/json', ...opts.headers },
      body: opts.rawBody !== undefined ? opts.rawBody : opts.body === undefined ? undefined : JSON.stringify(opts.body),
      signal: opts.signal,
    })
  } catch (err) {
    if (opts.signal?.aborted) throw err
    throw remember(new ApiError('network', url, err instanceof Error ? err.message : String(err)))
  }
  const text = await res.text()
  if (text === '') return { status: res.status, ok: res.ok, json: null }
  try {
    return { status: res.status, ok: res.ok, json: JSON.parse(text) as unknown }
  } catch {
    // A failing status with a non-JSON body (an HTML error page, plain text) is reported through status/ok with
    // json=null so callers can still classify it (e.g. 429); only a SUCCESS status with a broken body is an error.
    if (!res.ok) return { status: res.status, ok: false, json: null }
    throw remember(new ApiError('json', url, `respuesta no es JSON válido: ${text.slice(0, 120)}`, { status: res.status }))
  }
}

/** Fetch `url`, parse JSON and validate with `schema`. Throws ApiError (never returns unvalidated data). */
export async function apiRequest<S extends z.ZodType>(url: string, schema: S, opts: RequestOptions = {}): Promise<z.infer<S>> {
  const { status, ok, json } = await apiFetchJson(url, opts)
  if (!ok && !opts.acceptHttpError) {
    const sb = ServerErrorBody.safeParse(json)
    throw remember(new ApiError('http', url, `HTTP ${status}${sb.success && sb.data.message ? `: ${sb.data.message}` : ''}`, {
      status, serverError: sb.success ? sb.data.error ?? null : null, serverMessage: sb.success ? sb.data.message ?? null : null,
    }))
  }
  const parsed = schema.safeParse(json)
  if (!parsed.success) {
    throw remember(new ApiError('schema', url, `la respuesta no cumple el contrato: ${describeZodError(parsed.error)}`, { status }))
  }
  return parsed.data as z.infer<S>
}

export function noteApiError(err: ApiError): ApiError { return remember(err) }

export const apiGet = <S extends z.ZodType>(url: string, schema: S, opts: Omit<RequestOptions, 'method' | 'body'> = {}) => apiRequest(url, schema, { ...opts, method: 'GET' })
export const apiPost = <S extends z.ZodType>(url: string, schema: S, body?: unknown, opts: Omit<RequestOptions, 'method' | 'body'> = {}) => apiRequest(url, schema, { ...opts, method: 'POST', body })
export const apiDelete = <S extends z.ZodType>(url: string, schema: S, body?: unknown, opts: Omit<RequestOptions, 'method' | 'body'> = {}) => apiRequest(url, schema, { ...opts, method: 'DELETE', body })

/** Like apiRequest but never throws: { ok:true, data } | { ok:false, error } (for fire-and-forget buttons). */
export async function apiTry<S extends z.ZodType>(url: string, schema: S, opts: RequestOptions = {}): Promise<{ ok: true; data: z.infer<S> } | { ok: false; error: ApiError }> {
  try {
    return { ok: true, data: await apiRequest(url, schema, opts) }
  } catch (err) {
    return { ok: false, error: err instanceof ApiError ? err : remember(new ApiError('network', url, err instanceof Error ? err.message : String(err))) }
  }
}

/** Empty-object schema for endpoints whose body we do not read (still must be valid JSON). */
export const AnyJson = z.unknown()

/** GET that treats 404 as "this optional file/record does not exist" (-> null). Any other failure, or a body that
 * does not match the schema, throws ApiError - so a malformed export is a visible error, never a silent null. */
export async function apiGetOptional<S extends z.ZodType>(url: string, schema: S, opts: Omit<RequestOptions, 'method' | 'body'> = {}): Promise<z.infer<S> | null> {
  const { status, ok, json } = await apiFetchJson(url, { ...opts, method: 'GET' })
  if (status === 404) return null
  if (!ok) throw noteApiError(new ApiError('http', url, `HTTP ${status}`, { status }))
  const parsed = schema.safeParse(json)
  if (!parsed.success) throw noteApiError(new ApiError('schema', url, `la respuesta no cumple el contrato: ${describeZodError(parsed.error)}`, { status }))
  return parsed.data as z.infer<S>
}
