import { useEffect, useRef, useState } from 'react'
import type { DocType, KnowledgeDocument } from '@/api/endpoints/knowledge'
import { Button } from '@/components/ui/Button'
import { UploadIcon } from '@/components/ui/icons'
import { cn } from '@/lib/cn'
import { UPLOAD_ACCEPT, uploadProblem } from './files'
import { isBusy, stageAnnouncement } from './uploadTracker'
import { UploadTracker } from './UploadTracker'
import { useUploadTracker } from './useUploadTracker'

/** What the page does with a finished upload. */
export type UploadHandlers = {
  /** A file was added; the page highlights its row. */
  onUploaded?: (doc: KnowledgeDocument) => void
  /** "Check this bill" on the result of a bill upload. */
  onCheckBill?: (id: string) => void
}

type UploadDropzoneProps = UploadHandlers & {
  docType: DocType
  label: string
  hint: string
  /** True from the first byte until the result is dismissed. */
  onActiveChange?: (active: boolean) => void
}

/** Drop or pick one file; it is uploaded as `docType` to the active home, with a staged progress tracker. */
export function UploadDropzone({
  docType,
  label,
  hint,
  onUploaded,
  onCheckBill,
  onActiveChange,
}: UploadDropzoneProps) {
  const input = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)
  const [note, setNote] = useState<string | null>(null)
  const { state, previewUrl, start, cancel, reset } = useUploadTracker({ docType, onUploaded })
  const busy = isBusy(state)
  const active = state.stage !== 'idle'

  useEffect(() => {
    onActiveChange?.(active)
  }, [active, onActiveChange])

  const send = (file: File | undefined) => {
    if (!file) return
    if (busy) {
      setNote('One file at a time. Drop the next one when this upload has finished.')
      return
    }
    const problem = uploadProblem(file)
    setNote(problem)
    if (problem) return
    if (state.stage !== 'idle') reset()
    start(file)
  }

  const pickAnother = () => {
    reset()
    setNote(null)
    input.current?.click()
  }

  return (
    <div
      onDragOver={(event) => {
        event.preventDefault()
        if (!busy) setDragging(true)
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(event) => {
        event.preventDefault()
        setDragging(false)
        send(event.dataTransfer.files[0])
      }}
      aria-busy={busy}
    >
      <p aria-live="polite" className="sr-only">
        {stageAnnouncement(state)}
      </p>
      <input
        ref={input}
        type="file"
        accept={UPLOAD_ACCEPT}
        className="sr-only"
        tabIndex={-1}
        disabled={busy}
        onChange={(event) => {
          send(event.target.files?.[0])
          event.target.value = '' // picking the same file again still fires a change
        }}
        aria-label={label}
      />
      {active ? (
        <UploadTracker
          state={state}
          previewUrl={previewUrl}
          onCancel={cancel}
          onDone={reset}
          onRetry={pickAnother}
          onCheckBill={onCheckBill}
        />
      ) : (
        <div
          className={cn(
            'flex flex-col items-center justify-center gap-3 rounded-[14px] border border-dashed px-6 py-10 text-center transition-colors',
            dragging ? 'border-volta bg-volta/5' : 'border-line-strong',
          )}
        >
          <span className="grid size-12 place-items-center rounded-full bg-volta/12 text-accent-ink">
            <UploadIcon size={20} />
          </span>
          <p className="text-[13px] font-semibold text-ink">{label}</p>
          <p className="text-[11px] text-mute">{hint}</p>
          <Button size="xs" variant="subtle" onClick={() => input.current?.click()}>
            Choose file
          </Button>
        </div>
      )}
      {note && (
        <p role="alert" className="mt-2 text-center text-[12px] text-danger-ink">
          {note}
        </p>
      )}
    </div>
  )
}
