import type { KnowledgeDocument } from '@/api/endpoints/knowledge'
import { ConfirmDialog } from '@/components/app/ConfirmDialog'

/** Asks before a file is deleted for good. */
export function DeleteFileDialog({
  doc,
  pending,
  error,
  onConfirm,
  onCancel,
}: {
  doc: KnowledgeDocument | null
  pending: boolean
  error: string | null
  onConfirm: (doc: KnowledgeDocument) => void
  onCancel: () => void
}) {
  return (
    <ConfirmDialog
      open={doc !== null}
      title="Delete document"
      confirmLabel={pending ? 'Deleting…' : 'Delete'}
      danger
      pending={pending}
      error={error}
      onCancel={onCancel}
      onConfirm={() => doc && onConfirm(doc)}
    >
      Delete “<span className="text-ink">{doc?.title}</span>”? Suryaa will stop answering from it and the file
      is removed for good.
    </ConfirmDialog>
  )
}
