// One door to the backend. The browser only holds the app's own HttpOnly session cookie;
// the ERP sid never reaches it. The CSRF token lives in memory only (never localStorage).

export class ApiError extends Error {
  type: string
  status: number
  constructor(type: string, message: string, status: number) {
    super(message)
    this.type = type
    this.status = status
  }
}

let csrfToken = ''
export function setCsrf(token: string) {
  csrfToken = token
}

type Listener = (error: ApiError) => void
const sessionListeners = new Set<Listener>()

/** Called on any 401 so the session context can send the user to the sign-in page. */
export function onSessionExpired(listener: Listener) {
  sessionListeners.add(listener)
  return () => {
    sessionListeners.delete(listener)
  }
}

const SAFE = new Set(['GET', 'HEAD', 'OPTIONS'])

function errorFrom(status: number, body: unknown, statusText: string): ApiError {
  const detail = (body as { detail?: unknown } | null)?.detail
  if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
    const d = detail as { type?: string; message?: string }
    return new ApiError(d.type ?? 'Error', d.message ?? statusText, status)
  }
  // FastAPI request-validation errors arrive as a list
  if (Array.isArray(detail)) return new ApiError('ValidationError', 'Please check the form and try again.', status)
  return new ApiError('Error', statusText || 'Something went wrong', status)
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method ?? 'GET').toUpperCase()
  const headers: Record<string, string> = { Accept: 'application/json', ...((init.headers as Record<string, string>) ?? {}) }
  const isForm = typeof FormData !== 'undefined' && init.body instanceof FormData
  if (init.body && !isForm) headers['Content-Type'] = 'application/json'
  if (!SAFE.has(method) && csrfToken) headers['X-CW-CSRF'] = csrfToken
  let response: Response
  try {
    response = await fetch(path, { ...init, method, headers, credentials: 'same-origin' })
  } catch {
    throw new ApiError('NetworkError', 'Cannot reach the server. Check your connection and try again.', 0)
  }
  const body = await response.json().catch(() => null)
  if (!response.ok) {
    const error = errorFrom(response.status, body, response.statusText)
    if (response.status === 401) sessionListeners.forEach((l) => l(error))
    throw error
  }
  return body as T
}

export const api = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, data?: unknown) => request<T>(path, { method: 'POST', body: JSON.stringify(data ?? {}) }),
  postForm: <T>(path: string, data: FormData) => request<T>(path, { method: 'POST', body: data }),
  put: <T>(path: string, data?: unknown) => request<T>(path, { method: 'PUT', body: JSON.stringify(data ?? {}) }),
  patch: <T>(path: string, data?: unknown) => request<T>(path, { method: 'PATCH', body: JSON.stringify(data ?? {}) }),
  delete: <T>(path: string) => request<T>(path, { method: 'DELETE' }),
}

export const V1 = '/api/v1'
