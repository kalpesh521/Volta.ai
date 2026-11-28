import { useNavigate } from 'react-router'
import { knowledgeApi } from '@/api/endpoints/knowledge'
import { errorMessage } from '@/api/errors'
import { Badge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { PageHeader } from '@/components/app/PageHeader'
import { EmptyState, ErrorState, Skeleton } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { DownloadIcon, FileIcon, SparkleIcon, TrashIcon } from '@/components/ui/icons'
import { useDocumentMutations, useDocuments } from '@/features/documents/queries'
import { formatDay } from '@/lib/dates'
import { saveBlob } from '@/lib/download'
import { UploadDropzone } from './BillsPage'

const STATUS_TONE = {
  published: 'green',
  pending_review: 'yellow',
  rejected: 'red',
  superseded: 'neutral',
} as const
const DOC_TYPE = { electricity_bill: 'Bill', installation_warranty: 'Warranty' } as Record<string, string>

export default function DocumentsPage() {
  const navigate = useNavigate()
  const { data, isPending, isError, error, refetch } = useDocuments()
  const { remove } = useDocumentMutations()

  return (
    <>
      <PageHeader
        title="Documents"
        subtitle="Manuals, warranties and bills Suryaa can answer from. Private to your household."
      />
      <div className="flex flex-col gap-[14px]">
        <div className="grid gap-[14px] lg:grid-cols-[1.1fr_0.9fr]">
          <Card title="Upload">
            <UploadDropzone
              docType="installation_warranty"
              label="Drop an installation report or warranty"
              hint="PDF or text, up to 15 MB"
            />
          </Card>
          <Card title="Ask about your documents">
            <p className="text-[12px] text-ink-2">
              Suryaa answers from your files with page citations. If the answer isn’t in them, it says so.
            </p>
            <ul className="mt-4 flex flex-col gap-2">
              {[
                'What does my battery warranty cover?',
                'When was my system installed?',
                'What does error E04 mean?',
              ].map((q) => (
                <li key={q}>
                  <button
                    type="button"
                    onClick={() => navigate(`/app/suryaa?q=${encodeURIComponent(q)}`)}
                    className="min-h-9 rounded-full border border-line px-3 text-[12px] text-ink-2 hover:border-volta/40 hover:text-ink"
                  >
                    {q}
                  </button>
                </li>
              ))}
            </ul>
          </Card>
        </div>
        <Card title="Your files">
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
                    <tr key={doc.id}>
                      <td className="py-2.5 text-ink">{doc.title}</td>
                      <td className="py-2.5 text-ink-2">{DOC_TYPE[doc.doc_type] ?? doc.doc_type}</td>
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
                            onClick={async () => saveBlob(await knowledgeApi.download(doc.id), doc.title)}
                          >
                            <DownloadIcon size={15} />
                          </Button>
                          <Button
                            size="xs"
                            variant="ghost"
                            aria-label={`Delete ${doc.title}`}
                            disabled={remove.isPending}
                            onClick={() => remove.mutate(doc.id)}
                          >
                            <TrashIcon size={15} />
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
    </>
  )
}
