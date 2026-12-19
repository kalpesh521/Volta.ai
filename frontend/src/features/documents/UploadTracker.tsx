import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import type { KnowledgeDocument } from '@/api/endpoints/knowledge'
import { Button } from '@/components/ui/Button'
import { AlertIcon, CheckIcon, DocIcon, SparkleIcon } from '@/components/ui/icons'
import { useNow } from '@/hooks/useNow'
import { cn } from '@/lib/cn'
import { ExtractionBadge } from './ExtractionBadge'
import { DOC_TYPE_LABEL, extractionNotice } from './files'
import { askAboutFileHref, isBill } from './library'
import {
  AUTO_COLLAPSE_MS,
  formatBytesProgress,
  formatElapsed,
  highlightedStep,
  isSlow,
  progressPercent,
  READING_STEPS,
  TRACKER_STEPS,
  trackerStep,
  type UploadState,
} from './uploadTracker'

type Active = Exclude<UploadState, { stage: 'idle' }>

/** Upload · Read · Ready, with the current step lit and a failed one marked. */
function Steps({ state }: { state: Active }) {
  const { current, failed } = trackerStep(state)
  return (
    <ol aria-label="Upload progress" className="flex items-center gap-2">
      {TRACKER_STEPS.map((label, index) => {
        const done = index < current || (state.stage === 'done' && index === current)
        const isCurrent = index === current && !done
        const isFailed = failed && index === current
        return (
          <li
            key={label}
            aria-current={isCurrent ? 'step' : undefined}
            className="flex flex-1 items-center gap-2"
          >
            <span
              className={cn(
                'grid size-6 shrink-0 place-items-center rounded-full border text-[10px] font-semibold transition-colors',
                isFailed
                  ? 'border-danger/50 bg-danger/12 text-danger-ink'
                  : done
                    ? 'border-success/50 bg-success/15 text-success-ink'
                    : isCurrent
                      ? 'border-volta/60 bg-volta/12 text-accent-ink'
                      : 'border-line text-mute',
              )}
            >
              {isFailed ? '!' : done ? <CheckIcon size={12} /> : index + 1}
            </span>
            <span className={cn('text-[11px]', isCurrent || isFailed ? 'text-ink' : 'text-mute')}>
              {label}
            </span>
            {index < TRACKER_STEPS.length - 1 && (
              <span aria-hidden className="h-px flex-1 overflow-hidden rounded-full bg-line">
                <span
                  className={cn(
                    'block h-full bg-success/70 transition-[width] duration-500',
                    index < current || state.stage === 'done' ? 'w-full' : 'w-0',
                  )}
                />
              </span>
            )}
          </li>
        )
      })}
    </ol>
  )
}

const RING = 2 * Math.PI * 26

function UploadingView({
  state,
  onCancel,
}: {
  state: Extract<UploadState, { stage: 'uploading' }>
  onCancel: () => void
}) {
  const percent = progressPercent(state)
  return (
    <div className="flex items-center gap-4">
      <div
        role="progressbar"
        aria-label={`Uploading ${state.file.name}`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        className="relative size-16 shrink-0"
      >
        <svg viewBox="0 0 60 60" className="size-16 -rotate-90" aria-hidden>
          <circle cx="30" cy="30" r="26" fill="none" strokeWidth="5" className="stroke-line" />
          <circle
            cx="30"
            cy="30"
            r="26"
            fill="none"
            strokeWidth="5"
            strokeLinecap="round"
            className="stroke-volta transition-[stroke-dashoffset] duration-200"
            strokeDasharray={RING}
            strokeDashoffset={RING * (1 - percent / 100)}
          />
        </svg>
        <span className="absolute inset-0 grid place-items-center font-mono text-[13px] font-semibold text-ink tabular">
          {percent}%
        </span>
      </div>
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <p className="truncate text-[13px] font-semibold text-ink">{state.file.name}</p>
        <p className="font-mono text-[11px] text-mute tabular">
          {formatBytesProgress(state.loaded, state.total)}
        </p>
        <div>
          <Button size="xs" variant="subtle" className="mt-1" onClick={onCancel}>
            Cancel
          </Button>
        </div>
      </div>
    </div>
  )
}

/** The file being read: the photo itself, or a page sketch, with a scan line sweeping over it. */
function ScanPreview({ previewUrl }: { previewUrl: string | null }) {
  return (
    <div className="relative h-[112px] w-[88px] shrink-0 overflow-hidden rounded-[10px] border border-line bg-surface-2">
      {previewUrl ? (
        <img src={previewUrl} alt="" className="size-full object-cover" />
      ) : (
        <div aria-hidden className="flex size-full flex-col gap-1.5 p-3 pt-4">
          <DocIcon size={16} />
          {[80, 95, 60, 90, 70].map((width) => (
            <span key={width} className="h-1 rounded-full bg-line-strong" style={{ width: `${width}%` }} />
          ))}
        </div>
      )}
      <span aria-hidden className="pointer-events-none absolute inset-0 bg-volta/[0.06]" />
      {/* corner marks frame the "scanner" */}
      {[
        'top-1.5 left-1.5 border-t border-l',
        'top-1.5 right-1.5 border-t border-r',
        'bottom-1.5 left-1.5 border-b border-l',
        'bottom-1.5 right-1.5 border-b border-r',
      ].map((corner) => (
        <span key={corner} aria-hidden className={cn('absolute size-2.5 border-solar/80', corner)} />
      ))}
      <span
        aria-hidden
        className="absolute inset-x-1 h-[2px] rounded-full bg-solar shadow-[0_0_12px_2px_rgba(255,199,44,0.7)] motion-reduce:hidden"
        style={{ animation: 'scan-line 2.4s ease-in-out infinite' }}
      />
    </div>
  )
}

function ReadingView({
  state,
  previewUrl,
}: {
  state: Extract<UploadState, { stage: 'processing' }>
  previewUrl: string | null
}) {
  const elapsed = Math.max(0, useNow(1000) - state.since)
  const active = highlightedStep(elapsed)
  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-start gap-4">
        <ScanPreview previewUrl={previewUrl} />
        <div className="flex min-w-0 flex-1 flex-col gap-2">
          <div className="flex items-baseline justify-between gap-2">
            <p className="min-w-0 truncate text-[13px] font-semibold text-ink">Reading {state.file.name}</p>
            <span
              className="shrink-0 font-mono text-[11px] text-mute tabular"
              aria-label="Time spent reading"
            >
              {formatElapsed(elapsed)}
            </span>
          </div>
          <ul className="flex flex-col gap-1.5" aria-label="What Volta does with your file">
            {READING_STEPS.map((step, index) => (
              <li
                key={step}
                className={cn(
                  'flex items-center gap-2 text-[11px] transition-colors duration-500',
                  index === active ? 'text-ink' : 'text-mute',
                )}
              >
                <span
                  aria-hidden
                  className={cn(
                    'size-1.5 shrink-0 rounded-full transition-colors duration-500',
                    index === active ? 'bg-volta motion-safe:animate-pulse' : 'bg-line-strong',
                  )}
                />
                {step}
              </li>
            ))}
          </ul>
        </div>
      </div>
      <div
        role="progressbar"
        aria-label={`Reading ${state.file.name}`}
        aria-busy="true"
        className="shimmer h-1 w-full overflow-hidden rounded-full bg-volta/15"
      />
      {isSlow(elapsed) && <p className="text-[11px] text-ink-2">Photos and scans can take up to a minute.</p>}
    </div>
  )
}

function ReadyView({
  doc,
  onCheckBill,
  onDone,
}: {
  doc: KnowledgeDocument
  onCheckBill?: (id: string) => void
  onDone: () => void
}) {
  // Hovering or focusing the summary holds it open; otherwise the dropzone returns after a few seconds.
  const [hold, setHold] = useState(false)
  useEffect(() => {
    if (hold) return
    const timer = window.setTimeout(onDone, AUTO_COLLAPSE_MS)
    return () => window.clearTimeout(timer)
  }, [hold, onDone])
  const notice = extractionNotice(doc)
  const meta = [
    DOC_TYPE_LABEL[doc.doc_type] ?? 'Document',
    doc.page_count != null ? `${doc.page_count} ${doc.page_count === 1 ? 'page' : 'pages'}` : null,
  ].filter(Boolean)

  return (
    <div
      className="flex items-start gap-4"
      onMouseEnter={() => setHold(true)}
      onMouseLeave={() => setHold(false)}
      onFocus={() => setHold(true)}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setHold(false)
      }}
    >
      <span className="grid size-12 shrink-0 place-items-center rounded-full border border-success/40 bg-success/12 text-success-ink">
        <CheckIcon size={20} />
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-1.5">
        <p className="text-[13px] font-semibold break-words text-ink">Added “{doc.title}”</p>
        <p className="flex flex-wrap items-center gap-1.5 text-[11px] text-mute">
          {meta.join(' · ')}
          {/* A poor read gets the fuller notice below instead of the same words twice. */}
          {!notice && <ExtractionBadge doc={doc} />}
        </p>
        <p className="text-[11px] text-ink-2">
          {isBill(doc) ? 'Volta can check it against your meter now.' : 'Suryaa can answer from it now.'}
        </p>
        {notice && <p className="text-[11px] text-solar-ink">{notice}</p>}
        <div className="mt-1 flex flex-wrap gap-2">
          {isBill(doc) && onCheckBill && (
            <Button
              size="xs"
              variant="primary"
              onClick={() => {
                onCheckBill(doc.id)
                onDone()
              }}
            >
              Check this bill
            </Button>
          )}
          <Link
            to={askAboutFileHref(doc.title)}
            className="inline-flex h-8 items-center gap-1.5 rounded-[9px] border border-line px-3 text-[12px] text-ink hover:border-line-strong"
          >
            <SparkleIcon size={13} />
            Ask Suryaa about it
          </Link>
          <Button size="xs" variant="ghost" onClick={onDone}>
            Upload another
          </Button>
        </div>
      </div>
    </div>
  )
}

function FailedView({
  state,
  onRetry,
}: {
  state: Extract<UploadState, { stage: 'failed' | 'cancelled' }>
  onRetry: () => void
}) {
  const failed = state.stage === 'failed'
  const title = failed ? state.failure.title : 'Upload cancelled'
  const message = failed ? state.failure.message : `${state.file.name} was not saved.`
  return (
    <div className="flex items-start gap-4">
      <span
        className={cn(
          'grid size-12 shrink-0 place-items-center rounded-full border',
          failed ? 'border-danger/40 bg-danger/12 text-danger-ink' : 'border-line bg-surface-2 text-ink-2',
        )}
      >
        <AlertIcon size={18} />
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-1.5">
        <p className={cn('text-[13px] font-semibold', failed ? 'text-danger-ink' : 'text-ink')}>{title}</p>
        <p className="text-[12px] break-words text-ink-2">{message}</p>
        <div className="mt-1">
          <Button size="xs" variant="subtle" onClick={onRetry}>
            Try another file
          </Button>
        </div>
      </div>
    </div>
  )
}

type UploadTrackerProps = {
  state: Active
  previewUrl: string | null
  onCancel: () => void
  onDone: () => void
  onRetry: () => void
  onCheckBill?: (id: string) => void
}

/** The staged upload panel that stands in for the dropzone from the first byte until the result is read. */
export function UploadTracker({
  state,
  previewUrl,
  onCancel,
  onDone,
  onRetry,
  onCheckBill,
}: UploadTrackerProps) {
  return (
    <div className="flex flex-col gap-4 rounded-[14px] border border-line bg-surface-2/40 p-4 motion-safe:animate-[fadeIn_300ms_ease-out]">
      <Steps state={state} />
      {state.stage === 'uploading' ? (
        <UploadingView state={state} onCancel={onCancel} />
      ) : state.stage === 'processing' ? (
        <ReadingView state={state} previewUrl={previewUrl} />
      ) : state.stage === 'done' ? (
        <ReadyView doc={state.doc} onCheckBill={onCheckBill} onDone={onDone} />
      ) : (
        <FailedView state={state} onRetry={onRetry} />
      )}
    </div>
  )
}
