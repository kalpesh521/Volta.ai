import { useState } from 'react'
import type { DocType } from '@/api/endpoints/knowledge'
import { Card } from '@/components/app/Card'
import { Segmented } from '@/components/app/Choice'
import { DROP_COPY, UPLOAD_HINT } from './files'
import { addFileTypes } from './library'
import { UploadDropzone, type UploadHandlers } from './UploadDropzone'

/**
 * Upload any file the homeowner may add, a bill first. While no bill is on file the "No bills yet" card above
 * owns bill uploads, so this card offers only the other types and is titled for them.
 */
export function AddFileCard({ hasBills, ...handlers }: UploadHandlers & { hasBills: boolean }) {
  const types = addFileTypes(hasBills)
  const [picked, setPicked] = useState<DocType>(types[0]!.value)
  const [uploading, setUploading] = useState(false)
  // A bill arriving (or the last one deleted) changes the offered types; fall back to the first offered.
  const docType = types.some((option) => option.value === picked) ? picked : types[0]!.value
  const typeLabel = types.find((option) => option.value === docType)?.label

  return (
    <Card title={hasBills ? 'Add a file' : 'Add a warranty or report'}>
      {types.length > 1 && (
        <div className="mb-3 flex min-h-11 items-center">
          {/* Switching type mid-upload would restart the dropzone, so the picker waits until the upload is done. */}
          {uploading ? (
            <p className="text-[12px] text-mute">
              Adding as <span className="text-ink-2">{typeLabel}</span>
            </p>
          ) : (
            <Segmented label="Document type" value={docType} options={types} onChange={setPicked} />
          )}
        </div>
      )}
      <UploadDropzone
        key={docType}
        docType={docType}
        label={DROP_COPY[docType]}
        hint={UPLOAD_HINT}
        onActiveChange={setUploading}
        {...handlers}
      />
    </Card>
  )
}
