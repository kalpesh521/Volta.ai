export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: Record<string, unknown> = {},
  ) {
    super(message)
    this.name = 'ApiError'
  }

  get isUnauthorized() {
    return this.status === 401
  }

  get isForbidden() {
    return this.status === 403
  }

  get isNetwork() {
    return this.status === 0
  }
}

type Envelope = {
  success?: boolean
  error?: { code?: unknown; message?: unknown; [key: string]: unknown }
  detail?: unknown
}

const asText = (value: unknown) => (typeof value === 'string' && value.trim() ? value : undefined)

export function toApiError(status: number, body: unknown, fallback = 'Something went wrong'): ApiError {
  const envelope = (body ?? {}) as Envelope
  if (envelope.error && typeof envelope.error === 'object') {
    const { code, message, ...details } = envelope.error
    return new ApiError(status, asText(code) ?? 'error', asText(message) ?? fallback, details)
  }
  const detail = envelope.detail
  if (Array.isArray(detail)) {
    const first = detail[0] as { msg?: unknown } | undefined
    return new ApiError(status, 'validation_error', asText(first?.msg) ?? fallback)
  }
  return new ApiError(status, status === 404 ? 'not_found' : 'error', asText(detail) ?? fallback)
}

export const errorMessage = (error: unknown, fallback = 'Something went wrong. Please try again.') =>
  error instanceof ApiError ? error.message : fallback
