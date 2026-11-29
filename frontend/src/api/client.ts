import { useAuthStore } from '../store/auth'
import type { ApiError } from './types'

export const API_BASE = '/api'

export class HttpError extends Error {
  status: number
  code: string
  details: Record<string, unknown>

  constructor(status: number, code: string, message: string, details: Record<string, unknown> = {}) {
    super(message)
    this.name = 'HttpError'
    this.status = status
    this.code = code
    this.details = details
  }
}

let refreshPromise: Promise<string | null> | null = null

async function refreshAccessToken(): Promise<string | null> {
  if (refreshPromise) return refreshPromise

  refreshPromise = (async () => {
    try {
      const res = await fetch(`${API_BASE}/auth/refresh`, {
        method: 'POST',
        credentials: 'include',
        headers: {
          'X-Requested-With': 'fetch',
        },
      })
      if (!res.ok) {
        useAuthStore.getState().clearAuth()
        return null
      }
      const data = (await res.json()) as { access_token: string }
      useAuthStore.getState().setToken(data.access_token)
      return data.access_token
    } catch {
      useAuthStore.getState().clearAuth()
      return null
    } finally {
      refreshPromise = null
    }
  })()

  return refreshPromise
}

export interface RequestOptions extends Omit<RequestInit, 'body'> {
  body?: unknown
  skipAuth?: boolean
}

export async function apiFetch<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { body, skipAuth = false, headers: customHeaders, ...rest } = options
  const url = path.startsWith('http') ? path : `${API_BASE}${path.startsWith('/') ? path : `/${path}`}`

  const buildHeaders = (token: string | null): Record<string, string> => {
    const h: Record<string, string> = {
      ...(customHeaders as Record<string, string>),
    }
    if (body !== undefined && !(body instanceof FormData)) {
      h['Content-Type'] = 'application/json'
    }
    if (!skipAuth && token) {
      h['Authorization'] = `Bearer ${token}`
    }
    return h
  }

  const token = useAuthStore.getState().token
  const serializedBody =
    body === undefined ? undefined : body instanceof FormData ? body : JSON.stringify(body)

  let res = await fetch(url, {
    ...rest,
    credentials: 'include',
    headers: buildHeaders(token),
    body: serializedBody,
  })

  // On 401, attempt silent refresh once and retry
  if (res.status === 401 && !skipAuth && !path.includes('/auth/login') && !path.includes('/auth/refresh')) {
    const newToken = await refreshAccessToken()
    if (newToken) {
      res = await fetch(url, {
        ...rest,
        credentials: 'include',
        headers: buildHeaders(newToken),
        body: serializedBody,
      })
    }
  }

  if (res.status === 204) {
    return undefined as T
  }

  const text = await res.text()
  let parsed: unknown = null
  if (text) {
    try {
      parsed = JSON.parse(text)
    } catch {
      parsed = text
    }
  }

  if (!res.ok) {
    const errPayload = parsed as Partial<ApiError> | null
    const code = errPayload?.error?.code ?? 'SERVER_ERROR'
    const message = errPayload?.error?.message ?? `Request failed with status ${res.status}`
    const details = errPayload?.error?.details ?? {}
    throw new HttpError(res.status, code, message, details)
  }

  return parsed as T
}

export const api = {
  get: <T>(path: string, opts?: RequestOptions) => apiFetch<T>(path, { ...opts, method: 'GET' }),
  post: <T>(path: string, body?: unknown, opts?: RequestOptions) =>
    apiFetch<T>(path, { ...opts, method: 'POST', body }),
  patch: <T>(path: string, body?: unknown, opts?: RequestOptions) =>
    apiFetch<T>(path, { ...opts, method: 'PATCH', body }),
  put: <T>(path: string, body?: unknown, opts?: RequestOptions) =>
    apiFetch<T>(path, { ...opts, method: 'PUT', body }),
  delete: <T>(path: string, opts?: RequestOptions) =>
    apiFetch<T>(path, { ...opts, method: 'DELETE' }),
}
