import { useState } from 'react'
import { useNavigate } from 'react-router'
import { knowledgeApi, type DocType, type KnowledgeDocument } from '@/api/endpoints/knowledge'
import { errorMessage } from '@/api/errors'
import { Badge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { Segmented } from '@/components/app/Choice'
import { Modal } from '@/components/app/Modal'
import { PageHeader } from '@/components/app/PageHeader'
import { EmptyState, ErrorState, Skeleton, Spinner } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { DownloadIcon, FileIcon, SparkleIcon, TrashIcon } from '@/components/ui/icons'
import { DOC_TYPE_LABEL, downloadName, USER_DOC_TYPES } from '@/features/documents/files'
import { useDocumentMutations, useDocuments } from '@/features/documents/queries'
import { UploadDropzone } from '@/features/documents/UploadDropzone'
import { formatDay } from '@/lib/dates'
import { saveBlob } from '@/lib/download'

const STATUS_TONE = {
  published: 'green',
  pending_review: 'yellow',
  rejected: 'red',
  superseded: 'neutral',
} as const

const DROP_COPY: Record<DocType, string> = {
  installation_warranty: 'Drop a warranty or installation report',
  electricity_bill: 'Drop an electricity bill',
}

export default function DocumentsPage() {
  const navigate = useNavigate()
  const { data, isPending, isError, error, refetch } = useDocuments()
  const { remove } = useDocumentMutations()
  const [docType, setDocType] = useState<DocType>('installation_warranty')
  const [confirm, setConfirm] = useState<KnowledgeDocument | null>(null)
  const [downloading, setDownloading] = useState<string | null>(null)
  const [downloadError, setDownloadError] = useState<string | null>(null)

  const download = async (doc: KnowledgeDocument) => {
    setDownloading(doc.id)
    setDownloadError(null)
    try {
      const blob = await knowledgeApi.download(doc.id)
      saveBlob(blob, downloadName(doc, blob.type))
    } catch (failure) {
      setDownloadError(`Couldn’t download “${doc.title}”. ${errorMessage(failure)}`)
    } finally {
      setDownloading(null)
    }
  }

  const askDelete = (doc: KnowledgeDocument) => {
    remove.reset()
    setConfirm(doc)
  }

  const deleting = (id: string) => remove.isPending && remove.variables === id

  return (
    <>
      <PageHeader
        title="Documents"
        subtitle="Warranties, installation reports and bills Suryaa can answer from. Only you can see them."
      />
      <div className="flex flex-col gap-[14px]">
        <div className="grid gap-[14px] lg:grid-cols-[1.1fr_0.9fr]">
          <Card title="Upload">
            <div className="mb-3 flex flex-col gap-2">
              <Segmented label="Document type" value={docType} options={USER_DOC_TYPES} onChange={setDocType} />
              <p className="text-[11px] text-mute">Files you add here belong to the home you are viewing.</p>
            </div>
            <UploadDropzone
              key={docType}
              docType={docType}
              label={DROP_COPY[docType]}
              hint="PDF, TXT or Markdown, up to 15 MB"
            />
          </Card>
          <Card title="Ask about your documents">
            <p className="text-[12px] text-ink-2">
              Suryaa answers from your files with page citations. If the answer isn’t in them, it says so.
            </p>
            <ul className="mt-4 flex flex-col gap-2">
              {['What does my battery warranty cover?', 'When was my system installed?', 'How many units were on my last bill?'].map(
                (q) => (
                  <li key={q}>
                    <button
                      type="button"
                      onClick={() => navigate(`/app/suryaa?q=${encodeURIComponent(q)}`)}
                      className="min-h-9 rounded-full border border-line px-3 text-[12px] text-ink-2 hover:border-volta/40 hover:text-ink"
                    >
                      {q}
                    </button>
                  </li>
                ),
              )}
            </ul>
          </Card>
        </div>
        <Card title="Your files">
          {downloadError && (
            <p role="alert" className="mb-3 text-[12px] text-danger-ink">
              {downloadError}
            </p>
          )}
          {isPending ? (
            <Skeleton className="h-32 w-full" />
          ) : isError ? (
            <ErrorState message={errorMessage(error)} onRetry={() => void refetch()} />
          ) : !data.length ? (
            <EmptyState
              icon={<FileIcon />}
              title="No documents yet"
              body="Upload your warranty, installation report or a bill."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[620px] text-[12px]">
                <thead>
                  <tr className="text-left text-[10px] text-mute uppercase">
                    <th className="pb-2 font-normal">Document</th>
                    <th className="pb-2 font-normal">Type</th>
                    <th className="pb-2 font-normal">Pages</th>
                    <th className="pb-2 font-normal">Added</th>
                    <th className="pb-2 font-normal">Status</th>
                    <th className="pb-2" />
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {data.map((doc) => (
                    <tr key={doc.id} aria-busy={deleting(doc.id) || downloading === doc.id}>
                      <td className="py-2.5 text-ink">{doc.title}</td>
                      <td className="py-2.5 text-ink-2">{DOC_TYPE_LABEL[doc.doc_type] ?? 'Document'}</td>
                      <td className="py-2.5 font-mono text-ink-2">{doc.page_count ?? '—'}</td>
                      <td className="py-2.5 text-ink-2">{formatDay(doc.created_at)}</td>
                      <td className="py-2.5">
                        <Badge tone={STATUS_TONE[doc.status]}>{doc.status.replace('_', ' ')}</Badge>
                      </td>
                      <td className="py-2.5">
                        <span className="flex justify-end gap-1">
                          <Button
                            size="xs"
                            variant="ghost"
                            aria-label={`Ask about ${doc.title}`}
                            onClick={() =>
                              navigate(`/app/suryaa?q=${encodeURIComponent(`What does “${doc.title}” say?`)}`)
                            }
                          >
                            <SparkleIcon size={15} />
                          </Button>
                          <Button
                            size="xs"
                            variant="ghost"
                            aria-label={`Download ${doc.title}`}
                            disabled={downloading === doc.id}
                            onClick={() => void download(doc)}
                          >
                            {downloading === doc.id ? <Spinner /> : <DownloadIcon size={15} />}
                          </Button>
                          <Button
                            size="xs"
                            variant="ghost"
                            aria-label={`Delete ${doc.title}`}
                            disabled={deleting(doc.id)}
                            onClick={() => askDelete(doc)}
                          >
                            {deleting(doc.id) ? <Spinner /> : <TrashIcon size={15} />}
                          </Button>
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </div>
      <Modal open={confirm !== null} onClose={() => setConfirm(null)} title="Delete document">
        <div className="flex flex-col gap-4 p-5">
          <p className="text-[13px] text-ink-2">
            Delete “<span className="text-ink">{confirm?.title}</span>”? Suryaa will stop answering from it and the
            file is removed for good.
          </p>
          {remove.isError && (
            <p role="alert" className="text-[12px] text-danger-ink">
              {errorMessage(remove.error)}
            </p>
          )}
          <div className="flex justify-end gap-2">
            <Button size="sm" variant="subtle" onClick={() => setConfirm(null)}>
              Cancel
            </Button>
            <Button
              size="sm"
              variant="danger"
              disabled={remove.isPending}
              onClick={() => confirm && remove.mutate(confirm.id, { onSuccess: () => setConfirm(null) })}
            >
              {remove.isPending ? 'Deleting…' : 'Delete'}
            </Button>
          </div>
        </div>
      </Modal>
    </>
  )
}
