import { useRef, useState } from 'react'
import type { DocType } from '@/api/endpoints/knowledge'
import { errorMessage } from '@/api/errors'
import { Spinner } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { UploadIcon } from '@/components/ui/icons'
import { cn } from '@/lib/cn'
import { titleFromFile, UPLOAD_ACCEPT, uploadProblem } from './files'
import { useDocumentMutations } from './queries'

/** Drop or pick one file; it is uploaded as `docType` to the active home. */
export function UploadDropzone({ docType, label, hint }: { docType: DocType; label: string; hint: string }) {
  const input = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)
  const [localError, setLocalError] = useState<string | null>(null)
  const { upload } = useDocumentMutations()

  const send = (file: File | undefined) => {
    if (!file || upload.isPending) return
    upload.reset()
    const problem = uploadProblem(file)
    setLocalError(problem)
    if (problem) return
    upload.mutate({ file, docType, title: titleFromFile(file.name) })
  }

  return (
    <div
      onDragOver={(event) => {
        event.preventDefault()
        setDragging(true)
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(event) => {
        event.preventDefault()
        setDragging(false)
        send(event.dataTransfer.files[0])
      }}
      className={cn(
        'flex flex-col items-center justify-center gap-3 rounded-[14px] border border-dashed px-6 py-10 text-center transition-colors',
        dragging ? 'border-volta bg-volta/5' : 'border-line-strong',
      )}
    >
      <span className="grid size-12 place-items-center rounded-full bg-volta/12 text-accent-ink">
        {upload.isPending ? <Spinner /> : <UploadIcon size={20} />}
      </span>
      <p className="text-[13px] font-semibold text-ink">{label}</p>
      <p className="text-[11px] text-mute">{hint}</p>
      <input
        ref={input}
        type="file"
        accept={UPLOAD_ACCEPT}
        className="sr-only"
        onChange={(event) => {
          send(event.target.files?.[0])
          event.target.value = '' // picking the same file again still fires a change
        }}
        aria-label={label}
      />
      <Button size="xs" variant="subtle" onClick={() => input.current?.click()} disabled={upload.isPending}>
        {upload.isPending ? 'Uploading…' : 'Choose file'}
      </Button>
      {(localError || upload.isError) && (
        <p role="alert" className="text-[12px] text-danger-ink">
          {localError ?? errorMessage(upload.error)}
        </p>
      )}
      {upload.isSuccess && (
        <p role="status" className="text-[12px] text-success-ink">
          Uploaded. Suryaa can answer from it now.
        </p>
      )}
    </div>
  )
}
