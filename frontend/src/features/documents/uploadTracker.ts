import type { KnowledgeDocument } from '@/api/endpoints/knowledge'
import { ApiError, errorMessage } from '@/api/errors'
import { uploadPercent } from '@/api/uploadProgress'

/**
 * The upload tracker's state machine and copy, free of React so every transition is unit tested:
 *
 *   idle → uploading(bytes) → processing(since) → done(document)
 *                     ↘ failed(error) | cancelled ↙
 *
 * Only the upload has a real percentage. Reading the file (OCR, masking personal details, the safety scan and
 * indexing) happens inside the same request on the server, so `processing` carries just when it started.
 */

export type UploadFile = { name: string; size: number; isImage: boolean }
type BusyStage = 'uploading' | 'processing'

export type UploadFailureKind = 'too_large' | 'unreadable' | 'ocr_unavailable' | 'network' | 'other'
export type UploadFailure = { kind: UploadFailureKind; title: string; message: string }

export type UploadState =
  | { stage: 'idle' }
  | { stage: 'uploading'; file: UploadFile; loaded: number; total: number }
  | { stage: 'processing'; file: UploadFile; since: number }
  | { stage: 'done'; file: UploadFile; doc: KnowledgeDocument }
  | { stage: 'failed'; file: UploadFile; failure: UploadFailure; during: BusyStage }
  | { stage: 'cancelled'; file: UploadFile; during: BusyStage }

export type UploadAction =
  | { type: 'start'; file: UploadFile }
  | { type: 'progress'; loaded: number; total: number }
  | { type: 'uploaded'; at: number }
  | { type: 'succeeded'; doc: KnowledgeDocument }
  | { type: 'failed'; failure: UploadFailure }
  | { type: 'cancelled' }
  | { type: 'reset' }

export const IDLE: UploadState = { stage: 'idle' }

/** True while a request is in flight: only one upload at a time. */
export const isBusy = (state: UploadState) => state.stage === 'uploading' || state.stage === 'processing'

export function uploadReducer(state: UploadState, action: UploadAction): UploadState {
  switch (action.type) {
    case 'start':
      return isBusy(state)
        ? state
        : { stage: 'uploading', file: action.file, loaded: 0, total: action.file.size }
    case 'progress':
      if (state.stage !== 'uploading') return state
      // Bytes only grow; a total of 0 means the browser could not tell, so keep the file size.
      return {
        ...state,
        loaded: Math.max(state.loaded, action.loaded),
        total: action.total > 0 ? action.total : state.total,
      }
    case 'uploaded':
      return state.stage === 'uploading' ? { stage: 'processing', file: state.file, since: action.at } : state
    case 'succeeded':
      return isBusyState(state) ? { stage: 'done', file: state.file, doc: action.doc } : state
    case 'failed':
      return isBusyState(state)
        ? { stage: 'failed', file: state.file, failure: action.failure, during: state.stage }
        : state
    case 'cancelled':
      return isBusyState(state) ? { stage: 'cancelled', file: state.file, during: state.stage } : state
    case 'reset':
      return isBusy(state) ? state : IDLE
  }
}

function isBusyState(state: UploadState): state is Extract<UploadState, { stage: BusyStage }> {
  return isBusy(state)
}

/** The percentage shown while uploading. */
export const progressPercent = (state: Extract<UploadState, { stage: 'uploading' }>) =>
  uploadPercent(state.loaded, state.total)

/** "1.2 of 3.4 MB" (or KB for small files), the unit chosen from the total. */
export function formatBytesProgress(loaded: number, total: number): string {
  const useMb = total >= 1024 * 1024
  const unit = useMb ? 1024 * 1024 : 1024
  const digits = useMb ? 1 : 0
  const show = (bytes: number) => (Math.min(bytes, total) / unit).toFixed(digits)
  return `${show(loaded)} of ${show(total)} ${useMb ? 'MB' : 'KB'}`
}

/** "8 s", "1 min 5 s": time spent reading, from whole seconds. */
export function formatElapsed(ms: number): string {
  const seconds = Math.max(0, Math.floor(ms / 1000))
  if (seconds < 60) return `${seconds} s`
  const rest = seconds % 60
  return rest ? `${Math.floor(seconds / 60)} min ${rest} s` : `${Math.floor(seconds / 60)} min`
}

/** What Volta does with a file while it reads it. They all finish together, so none is ticked on its own. */
export const READING_STEPS = [
  'Reading the text (OCR for photos)',
  'Hiding private details',
  'Checking for unsafe instructions',
  'Indexing it for search',
] as const

const STEP_MS = 2500
/** The reading step the gentle highlight rests on: it moves on every few seconds and wraps around. */
export const highlightedStep = (elapsedMs: number) =>
  Math.floor(Math.max(0, elapsedMs) / STEP_MS) % READING_STEPS.length

export const SLOW_AFTER_MS = 20_000
/** After a while, say that photos and scans take longer, so a long wait doesn't look stuck. */
export const isSlow = (elapsedMs: number) => elapsedMs >= SLOW_AFTER_MS

/** How long the "Ready" summary stays before the dropzone returns. */
export const AUTO_COLLAPSE_MS = 8000

/** The three steps of the tracker's header and which one is current. */
export const TRACKER_STEPS = ['Upload', 'Read', 'Ready'] as const
export function trackerStep(state: UploadState): { current: number; failed: boolean } {
  switch (state.stage) {
    case 'idle':
    case 'uploading':
      return { current: 0, failed: false }
    case 'processing':
      return { current: 1, failed: false }
    case 'done':
      return { current: 2, failed: false }
    case 'failed':
    case 'cancelled':
      return { current: state.during === 'uploading' ? 0 : 1, failed: true }
  }
}

/** The polite screen-reader line for each stage; it changes on stage changes only, never per percent. */
export function stageAnnouncement(state: UploadState): string {
  switch (state.stage) {
    case 'idle':
      return ''
    case 'uploading':
      return `Uploading ${state.file.name}.`
    case 'processing':
      return `Uploaded. Volta is reading ${state.file.name}.`
    case 'done':
      return `${state.doc.title} is ready.`
    case 'failed':
      return `${state.failure.title}. ${state.failure.message}`
    case 'cancelled':
      return 'Upload cancelled.'
  }
}

/** A failed upload in words the homeowner can act on; the server's own message is kept where it explains more. */
export function toUploadFailure(error: unknown): UploadFailure {
  if (!(error instanceof ApiError))
    return { kind: 'other', title: 'Couldn’t upload this file', message: errorMessage(error) }
  if (error.isNetwork) return { kind: 'network', title: 'Connection lost', message: error.message }
  switch (error.status) {
    case 413:
      return { kind: 'too_large', title: 'This file is too big', message: 'Upload a file of 15 MB or less.' }
    case 415:
    case 422:
      return { kind: 'unreadable', title: 'Couldn’t read this file', message: error.message }
    case 503:
      return {
        kind: 'ocr_unavailable',
        title: 'Reading photos is paused',
        message: `${error.message} A text PDF still works, or try the photo again later.`,
      }
    default:
      return { kind: 'other', title: 'Couldn’t upload this file', message: error.message }
  }
}
