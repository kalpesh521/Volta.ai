import { describe, expect, it } from 'vitest'
import type { KnowledgeDocument } from '@/api/endpoints/knowledge'
import { ApiError } from '@/api/errors'
import {
  formatBytesProgress,
  formatElapsed,
  highlightedStep,
  IDLE,
  isBusy,
  isSlow,
  progressPercent,
  READING_STEPS,
  stageAnnouncement,
  toUploadFailure,
  trackerStep,
  uploadReducer,
  type UploadAction,
  type UploadState,
} from './uploadTracker'

const file = { name: 'march.jpg', size: 4 * 1024 * 1024, isImage: true }
const doc = { id: 'd1', title: 'march' } as KnowledgeDocument
const failure = { kind: 'other' as const, title: 'Nope', message: 'Bad' }
const run = (...actions: UploadAction[]) => actions.reduce(uploadReducer, IDLE)

describe('uploadReducer', () => {
  it('walks idle → uploading → processing → done', () => {
    const uploading = run({ type: 'start', file })
    expect(uploading).toEqual({ stage: 'uploading', file, loaded: 0, total: file.size })
    const half = uploadReducer(uploading, { type: 'progress', loaded: file.size / 2, total: file.size })
    expect(half.stage === 'uploading' && progressPercent(half)).toBe(50)
    const processing = uploadReducer(half, { type: 'uploaded', at: 1000 })
    expect(processing).toEqual({ stage: 'processing', file, since: 1000 })
    expect(uploadReducer(processing, { type: 'succeeded', doc })).toEqual({ stage: 'done', file, doc })
  })

  it('never lets progress go backwards and keeps the file size when the total is unknown', () => {
    const state = run(
      { type: 'start', file },
      { type: 'progress', loaded: 300, total: 0 },
      { type: 'progress', loaded: 100, total: 0 },
    )
    expect(state).toMatchObject({ loaded: 300, total: file.size })
  })

  it('can finish straight from uploading when the body was too small to report its end', () => {
    expect(run({ type: 'start', file }, { type: 'succeeded', doc }).stage).toBe('done')
  })

  it('records which stage a failure or cancel happened in', () => {
    expect(run({ type: 'start', file }, { type: 'failed', failure })).toEqual({
      stage: 'failed',
      file,
      failure,
      during: 'uploading',
    })
    expect(run({ type: 'start', file }, { type: 'uploaded', at: 0 }, { type: 'cancelled' })).toEqual({
      stage: 'cancelled',
      file,
      during: 'processing',
    })
  })

  it('allows one upload at a time and ignores late events', () => {
    const busy = run({ type: 'start', file })
    expect(uploadReducer(busy, { type: 'start', file: { ...file, name: 'other.pdf' } })).toBe(busy)
    expect(uploadReducer(busy, { type: 'reset' })).toBe(busy)
    const cancelled = uploadReducer(busy, { type: 'cancelled' })
    expect(uploadReducer(cancelled, { type: 'succeeded', doc })).toBe(cancelled)
    expect(uploadReducer(cancelled, { type: 'progress', loaded: 9, total: 9 })).toBe(cancelled)
    expect(uploadReducer(IDLE, { type: 'uploaded', at: 1 })).toBe(IDLE)
  })

  it('returns to idle from any finished stage', () => {
    for (const end of [
      run({ type: 'start', file }, { type: 'succeeded', doc }),
      run({ type: 'start', file }, { type: 'failed', failure }),
      run({ type: 'start', file }, { type: 'cancelled' }),
    ])
      expect(uploadReducer(end, { type: 'reset' })).toBe(IDLE)
  })

  it('knows when it is busy', () => {
    expect(isBusy(IDLE)).toBe(false)
    expect(isBusy(run({ type: 'start', file }))).toBe(true)
    expect(isBusy(run({ type: 'start', file }, { type: 'uploaded', at: 0 }))).toBe(true)
    expect(isBusy(run({ type: 'start', file }, { type: 'succeeded', doc }))).toBe(false)
  })
})

describe('trackerStep', () => {
  it('points at the current step and the one that failed', () => {
    const at = (state: UploadState) => trackerStep(state)
    expect(at(run({ type: 'start', file }))).toEqual({ current: 0, failed: false })
    expect(at(run({ type: 'start', file }, { type: 'uploaded', at: 0 }))).toEqual({
      current: 1,
      failed: false,
    })
    expect(at(run({ type: 'start', file }, { type: 'succeeded', doc }))).toEqual({
      current: 2,
      failed: false,
    })
    expect(
      at(run({ type: 'start', file }, { type: 'uploaded', at: 0 }, { type: 'failed', failure })),
    ).toEqual({
      current: 1,
      failed: true,
    })
  })
})

describe('copy helpers', () => {
  it('formats bytes in MB for big files and KB for small ones', () => {
    expect(formatBytesProgress(1.2 * 1024 * 1024, 3.4 * 1024 * 1024)).toBe('1.2 of 3.4 MB')
    expect(formatBytesProgress(10 * 1024, 300 * 1024)).toBe('10 of 300 KB')
    expect(formatBytesProgress(500 * 1024, 300 * 1024)).toBe('300 of 300 KB')
  })

  it('formats the reading time', () => {
    expect(formatElapsed(0)).toBe('0 s')
    expect(formatElapsed(12_900)).toBe('12 s')
    expect(formatElapsed(60_000)).toBe('1 min')
    expect(formatElapsed(65_000)).toBe('1 min 5 s')
    expect(formatElapsed(-5)).toBe('0 s')
  })

  it('moves the highlight every 2.5 s and wraps around', () => {
    expect(highlightedStep(0)).toBe(0)
    expect(highlightedStep(2_499)).toBe(0)
    expect(highlightedStep(2_500)).toBe(1)
    expect(highlightedStep(2_500 * READING_STEPS.length)).toBe(0)
  })

  it('warns about slow photos after 20 s', () => {
    expect(isSlow(19_999)).toBe(false)
    expect(isSlow(20_000)).toBe(true)
  })

  it('announces stage changes only', () => {
    expect(stageAnnouncement(IDLE)).toBe('')
    expect(stageAnnouncement(run({ type: 'start', file }))).toBe('Uploading march.jpg.')
    const half = run({ type: 'start', file }, { type: 'progress', loaded: 99, total: 100 })
    expect(stageAnnouncement(half)).toBe('Uploading march.jpg.')
    expect(stageAnnouncement(run({ type: 'start', file }, { type: 'succeeded', doc }))).toBe(
      'march is ready.',
    )
    expect(stageAnnouncement(run({ type: 'start', file }, { type: 'cancelled' }))).toBe('Upload cancelled.')
  })
})

describe('toUploadFailure', () => {
  it('explains each server answer', () => {
    expect(toUploadFailure(new ApiError(413, 'error', 'Request Entity Too Large')).kind).toBe('too_large')
    expect(toUploadFailure(new ApiError(415, 'error', 'Unsupported file type'))).toMatchObject({
      kind: 'unreadable',
      message: 'Unsupported file type',
    })
    expect(toUploadFailure(new ApiError(422, 'unreadable', 'No text found in the photo'))).toMatchObject({
      kind: 'unreadable',
      message: 'No text found in the photo',
    })
    expect(toUploadFailure(new ApiError(503, 'ocr_unavailable', 'OCR is offline.')).message).toMatch(
      /^OCR is offline\. A text PDF still works/,
    )
    expect(toUploadFailure(new ApiError(0, 'network_error', 'Offline')).kind).toBe('network')
    expect(toUploadFailure(new ApiError(500, 'error', 'Boom'))).toMatchObject({
      kind: 'other',
      message: 'Boom',
    })
    expect(toUploadFailure(new Error('x')).kind).toBe('other')
  })
})
