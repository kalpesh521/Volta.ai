import { ApiError, toApiError } from './errors'

/**
 * Pure parts of uploads with progress. `fetch` cannot report how many bytes of the body were sent, so uploads
 * go through XMLHttpRequest (see `uploadWithProgress` in http.ts); these helpers keep its result handling the
 * same as `request`'s and are unit tested.
 */

export type UploadProgress = { loaded: number; total: number }

export type UploadCallbacks = {
  /** Bytes of the request body sent so far. Fires many times; throttle what you render, not this. */
  onProgress?: (progress: UploadProgress) => void
  /** The whole body has been sent; the server is now working on it. */
  onUploaded?: () => void
}

export const NETWORK_ERROR_MESSAGE = 'Can’t reach Volta right now. Check your connection.'

/** Whole percent sent, 0-100. An unknown total (0) reads as 0 rather than dividing by zero. */
export function uploadPercent(loaded: number, total: number): number {
  if (!(total > 0) || !(loaded > 0)) return 0
  return Math.min(100, Math.floor((loaded / total) * 100))
}

/** The response body the way `request` reads it: JSON when the server says so, else text, nothing for 204. */
export function parseXhrBody(status: number, text: string, contentType: string): unknown {
  if (status === 204 || !text) return undefined
  if (contentType.includes('application/json')) {
    try {
      return JSON.parse(text) as unknown
    } catch {
      return undefined
    }
  }
  return text
}

/** The ApiError for a finished XHR that failed; status 0 means the request never reached the server. */
export function xhrError(status: number, text: string, contentType: string, fallback?: string): ApiError {
  if (status === 0) return new ApiError(0, 'network_error', NETWORK_ERROR_MESSAGE)
  return toApiError(status, parseXhrBody(status, text, contentType), fallback)
}

/** What a cancelled upload rejects with: the same AbortError `fetch` uses, so callers handle both alike. */
export function abortError() {
  return new DOMException('The upload was cancelled.', 'AbortError')
}

export function isAbortError(error: unknown): boolean {
  return (error instanceof DOMException || error instanceof Error) && error.name === 'AbortError'
}
