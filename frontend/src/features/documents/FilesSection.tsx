import { useState } from 'react'
import type { KnowledgeDocument } from '@/api/endpoints/knowledge'
import { errorMessage } from '@/api/errors'
import { Card } from '@/components/app/Card'
import { EmptyState, ErrorState, Skeleton } from '@/components/app/States'
import { FileIcon } from '@/components/ui/icons'
import { DeleteFileDialog } from './DeleteFileDialog'
import { FileFilters } from './FileFilters'
import { FileRow } from './FileRow'
import { countFiles, EMPTY_FILES_COPY, filterFiles, type FileFilter } from './library'
import { useDocumentMutations } from './queries'
import { useFileDownload } from './useFileDownload'

type FilesSectionProps = {
  docs: KnowledgeDocument[] | undefined
  isPending: boolean
  error: unknown
  onRetry: () => void
  filter: FileFilter
  onFilterChange: (filter: FileFilter) => void
  /** The bill the Bill check card is showing, marked in the list. */
  checkedBillId: string | null
  /** A file just added, briefly highlighted. */
  highlightId?: string | null
  onCheckBill: (id: string) => void
  onDeleted: (doc: KnowledgeDocument) => void
}

/** Every file of the home in one list, filtered by type, with download, ask, delete and (for bills) check. */
export function FilesSection({
  docs,
  isPending,
  error,
  onRetry,
  filter,
  onFilterChange,
  checkedBillId,
  highlightId,
  onCheckBill,
  onDeleted,
}: FilesSectionProps) {
  const { remove } = useDocumentMutations()
  const { download, downloadingId, error: downloadError } = useFileDownload()
  const [confirm, setConfirm] = useState<KnowledgeDocument | null>(null)

  const askDelete = (doc: KnowledgeDocument) => {
    remove.reset()
    setConfirm(doc)
  }
  const deleteFile = (doc: KnowledgeDocument) =>
    remove.mutate(doc.id, {
      onSuccess: () => {
        setConfirm(null)
        onDeleted(doc)
      },
    })

  const shown = docs ? filterFiles(docs, filter) : []
  const empty = EMPTY_FILES_COPY[filter]

  return (
    <Card title="Your files">
      {docs && (
        <div className="mb-2 flex flex-col gap-2">
          <FileFilters value={filter} counts={countFiles(docs)} onChange={onFilterChange} />
          <p className="text-[11px] text-mute">
            Files belong to the home you are viewing. Only you can see them.
          </p>
        </div>
      )}
      {downloadError && (
        <p role="alert" className="my-2 text-[12px] text-danger-ink">
          {downloadError}
        </p>
      )}
      {isPending ? (
        <Skeleton className="h-32 w-full" />
      ) : error ? (
        <ErrorState message={errorMessage(error)} onRetry={onRetry} />
      ) : !shown.length ? (
        <EmptyState icon={<FileIcon />} title={empty.title} body={empty.body} />
      ) : (
        <ul
          aria-label={`${shown.length} ${shown.length === 1 ? 'file' : 'files'}`}
          className="divide-y divide-line"
        >
          {shown.map((doc) => (
            <FileRow
              key={doc.id}
              doc={doc}
              checked={doc.id === checkedBillId}
              highlighted={doc.id === highlightId}
              downloading={downloadingId === doc.id}
              deleting={remove.isPending && remove.variables === doc.id}
              onCheck={onCheckBill}
              onDownload={(file) => void download(file)}
              onDelete={askDelete}
            />
          ))}
        </ul>
      )}
      <DeleteFileDialog
        doc={confirm}
        pending={remove.isPending}
        error={remove.isError ? errorMessage(remove.error) : null}
        onConfirm={deleteFile}
        onCancel={() => setConfirm(null)}
      />
    </Card>
  )
}
