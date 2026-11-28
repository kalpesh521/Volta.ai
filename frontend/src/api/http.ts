import { ApiError, toApiError } from './errors'

export const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '/api').replace(/\/$/, '')

type Query = Record<string, string | number | boolean | null | undefined>

export type RequestOptions = {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: unknown
  query?: Query
  auth?: boolean
  headers?: Record<string, string>
  signal?: AbortSignal
}

type SessionHooks = {
  getAccessToken: () => string | null
  refreshAccessToken: () => Promise<string | null>
  onSessionExpired: () => void
}

let hooks: SessionHooks = {
  getAccessToken: () => null,
  refreshAccessToken: async () => null,
  onSessionExpired: () => undefined,
}

export const configureSession = (next: SessionHooks) => {
  hooks = next
}

export function buildUrl(path: string, query?: Query) {
  const url = `${API_BASE}${path.startsWith('/') ? path : `/${path}`}`
  if (!query) return url
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== null && value !== '') params.set(key, String(value))
  }
  const qs = params.toString()
  return qs ? `${url}?${qs}` : url
}

async function readBody(response: Response): Promise<unknown> {
  if (response.status === 204) return undefined
  const type = response.headers.get('content-type') ?? ''
  if (type.includes('application/json')) return response.json().catch(() => undefined)
  return response.text().catch(() => undefined)
}

async function send(path: string, options: RequestOptions, token: string | null): Promise<Response> {
  const { method = 'GET', body, query, headers = {}, signal } = options
  const isForm = body instanceof FormData
  const finalHeaders: Record<string, string> = { Accept: 'application/json', ...headers }
  if (body !== undefined && !isForm) finalHeaders['Content-Type'] = 'application/json'
  if (token) finalHeaders.Authorization = `Bearer ${token}`
  try {
    return await fetch(buildUrl(path, query), {
      method,
      headers: finalHeaders,
      body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
      credentials: 'include',
      signal,
    })
  } catch (cause) {
    if ((cause as Error).name === 'AbortError') throw cause
    throw new ApiError(0, 'network_error', 'Can’t reach Volta right now. Check your connection.')
  }
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const auth = options.auth ?? true
  let response = await send(path, options, auth ? hooks.getAccessToken() : null)

  if (response.status === 401 && auth) {
    const token = await hooks.refreshAccessToken()
    if (!token) {
      hooks.onSessionExpired()
      throw toApiError(401, await readBody(response), 'Your session has ended. Please sign in again.')
    }
    response = await send(path, options, token)
  }

  const body = await readBody(response)
  if (!response.ok) throw toApiError(response.status, body)
  return body as T
}

export async function requestBlob(path: string, options: RequestOptions = {}): Promise<Blob> {
  let response = await send(path, options, hooks.getAccessToken())
  if (response.status === 401) {
    const token = await hooks.refreshAccessToken()
    if (token) response = await send(path, options, token)
  }
  if (!response.ok) throw toApiError(response.status, await readBody(response))
  return response.blob()
}

export const getAccessToken = () => hooks.getAccessToken()
export const refreshAccessToken = () => hooks.refreshAccessToken()
