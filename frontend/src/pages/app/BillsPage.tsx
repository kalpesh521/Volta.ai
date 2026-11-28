import { useRef, useState } from 'react'
import { Link } from 'react-router'
import { errorMessage } from '@/api/errors'
import { Badge, SampleBadge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { PageHeader } from '@/components/app/PageHeader'
import { EmptyState, ErrorState, Skeleton, Spinner } from '@/components/app/States'
import { StatTile } from '@/components/app/StatTile'
import { Button } from '@/components/ui/Button'
import { FileIcon, UploadIcon } from '@/components/ui/icons'
import { useDocumentMutations, useDocuments } from '@/features/documents/queries'
import { useOnboardingSummary } from '@/features/onboarding/queries'
import { formatDay } from '@/lib/dates'
import { formatInr } from '@/lib/format'
import { cn } from '@/lib/cn'
import { SAMPLE } from '@/mocks'

const ACCEPT = '.pdf,.txt,.md'
const MAX_BYTES = 15 * 1024 * 1024

export function UploadDropzone({
  docType,
  label,
  hint,
}: {
  docType: 'electricity_bill' | 'installation_warranty'
  label: string
  hint: string
}) {
  const input = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)
  const [localError, setLocalError] = useState<string | null>(null)
  const { upload } = useDocumentMutations()

  const send = (file: File | undefined) => {
    if (!file) return
    setLocalError(null)
    if (file.size > MAX_BYTES) return setLocalError('That file is larger than 15 MB.')
    upload.mutate({ file, docType, title: file.name.replace(/\.[^.]+$/, '') })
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
        accept={ACCEPT}
        className="sr-only"
        onChange={(event) => send(event.target.files?.[0])}
        aria-label={label}
      />
      <Button size="xs" variant="subtle" onClick={() => input.current?.click()} disabled={upload.isPending}>
        Choose file
      </Button>
      {(localError || upload.isError) && (
        <p role="alert" className="text-[12px] text-danger">
          {localError ?? errorMessage(upload.error)}
        </p>
      )}
      {upload.isSuccess && <p className="text-[12px] text-success">Uploaded. Volta is reading it now.</p>}
    </div>
  )
}

export default function BillsPage() {
  const { data: docs, isPending, isError, error, refetch } = useDocuments()
  const { data: summary } = useOnboardingSummary()
  const bills = docs?.filter((doc) => doc.doc_type === 'electricity_bill') ?? []
  const latest = bills.find((doc) => doc.bill?.amount_inr != null)
  const grid = summary?.grid
  const { billCheck, tariffSlots } = SAMPLE

  return (
    <>
      <PageHeader
        title="Bills & tariff"
        subtitle="Upload a bill. Volta reads it and checks it against your meter."
        actions={
          <>
            <Link
              to="/app/bills/what-if"
              className="inline-flex h-9 items-center rounded-[9px] border border-line px-3 text-[12px] text-ink hover:border-line-strong"
            >
              What-if simulator
            </Link>
            <Link
              to="/app/settings/tariff"
              className="inline-flex h-9 items-center rounded-[9px] border border-line px-3 text-[12px] text-ink hover:border-line-strong"
            >
              Tariff settings
            </Link>
          </>
        }
      />
      <div className="flex flex-col gap-[14px]">
        <div className="grid gap-[14px] sm:grid-cols-3">
          <StatTile
            label="Last bill"
            value={latest?.bill?.amount_inr != null ? formatInr(latest.bill.amount_inr) : '—'}
            footer={latest ? formatDay(latest.created_at) : 'Upload a bill to start'}
            footerTone="muted"
          />
          <StatTile
            label="Units billed"
            value={latest?.bill?.units_kwh ?? '—'}
            unit="kWh"
            footer={latest?.bill?.tariff_category ?? undefined}
            footerTone="muted"
          />
          <StatTile
            label="Bills on file"
            value={bills.length}
            footer="Private to your household"
            footerTone="muted"
          />
        </div>
        <div className="grid gap-[14px] lg:grid-cols-2">
          <Card title="Upload a bill">
            <UploadDropzone
              docType="electricity_bill"
              label="Drop your electricity bill here"
              hint="PDF or text, up to 15 MB"
            />
          </Card>
          <Card title="Bill check" action={<SampleBadge />}>
            <div className="flex flex-col gap-3 text-[12px]">
              <Badge tone="orange" dot className="w-fit">
                Review required
              </Badge>
              <div className="flex justify-between">
                <span className="text-mute">Expected from your meter</span>
                <span className="font-mono text-ink">{formatInr(billCheck.expected)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-mute">On the bill</span>
                <span className="font-mono text-ink">{formatInr(billCheck.entered)}</span>
              </div>
              <div className="flex justify-between border-t border-line pt-3">
                <span className="text-ink-2">Difference</span>
                <span className="font-mono text-accent-ink">
                  {formatInr(billCheck.entered - billCheck.expected)}
                </span>
              </div>
              <p className="text-[11px] text-mute">
                Suryaa compares what your system imported and exported with the bill’s units and charges.
              </p>
            </div>
          </Card>
        </div>
        <Card title="Bill history">
          {isPending ? (
            <Skeleton className="h-24 w-full" />
          ) : isError ? (
            <ErrorState message={errorMessage(error)} onRetry={() => void refetch()} />
          ) : !bills.length ? (
            <EmptyState
              icon={<FileIcon />}
              title="No bills yet"
              body="Upload your last electricity bill and Volta will check it for you."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[560px] text-[12px]">
                <thead>
                  <tr className="text-left text-[10px] text-mute uppercase">
                    <th className="pb-2 font-normal">Bill</th>
                    <th className="pb-2 font-normal">Uploaded</th>
                    <th className="pb-2 text-right font-normal">Units</th>
                    <th className="pb-2 text-right font-normal">Amount</th>
                    <th className="pb-2 text-right font-normal">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {bills.map((bill) => (
                    <tr key={bill.id}>
                      <td className="py-2.5 text-ink">{bill.title}</td>
                      <td className="py-2.5 text-ink-2">{formatDay(bill.created_at)}</td>
                      <td className="py-2.5 text-right font-mono text-ink">{bill.bill?.units_kwh ?? '—'}</td>
                      <td className="py-2.5 text-right font-mono text-ink">
                        {bill.bill?.amount_inr != null ? formatInr(bill.bill.amount_inr) : '—'}
                      </td>
                      <td className="py-2.5 text-right">
                        <Badge
                          tone={
                            bill.status === 'published'
                              ? 'green'
                              : bill.status === 'rejected'
                                ? 'red'
                                : 'yellow'
                          }
                        >
                          {bill.status.replace('_', ' ')}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
        <div className="grid grid-cols-2 gap-[14px] xl:grid-cols-4">
          <StatTile
            label="Energy charge"
            value={grid ? `₹${grid.energy_charge_inr_per_kwh.toFixed(2)}` : '—'}
            unit="/unit"
            footerTone="muted"
            footer={grid?.tariff_type}
          />
          <StatTile
            label="Export credit"
            value={grid ? `₹${grid.export_credit_inr_per_kwh.toFixed(2)}` : '—'}
            unit="/unit"
            footerTone="muted"
            footer={grid?.meter_type}
          />
          <StatTile
            label="Sanctioned load"
            value={grid?.sanctioned_load_kw ?? '—'}
            unit="kW"
            footerTone="muted"
            footer={grid?.discom ?? undefined}
          />
          <StatTile
            label="Peak window"
            value={tariffSlots[0].window}
            footer="Sample ToD slot"
            footerTone="muted"
          />
        </div>
      </div>
    </>
  )
}
