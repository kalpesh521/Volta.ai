import { Link } from 'react-router'
import type { BillCheck, NetMetering } from '@/api/endpoints/billing'
import { errorMessage } from '@/api/errors'
import { Badge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { PageHeader } from '@/components/app/PageHeader'
import { EmptyState, ErrorState, Skeleton } from '@/components/app/States'
import { StatTile } from '@/components/app/StatTile'
import { FileIcon } from '@/components/ui/icons'
import { BILL_CHECK_BADGE, energyTile, exportTile, keyTodWindow } from '@/features/billing/billView'
import { netMeteringView } from '@/features/billing/netMeteringView'
import { useBillCheck, useNetMetering } from '@/features/billing/queries'
import { useDocuments } from '@/features/documents/queries'
import { UploadDropzone } from '@/features/documents/UploadDropzone'
import { useOnboardingSummary } from '@/features/onboarding/queries'
import { formatDay } from '@/lib/dates'
import { formatInr } from '@/lib/format'

function Row({ label, value, strong }: { label: string; value: string; strong?: boolean }) {
  return (
    <div className={strong ? 'flex justify-between border-t border-line pt-3' : 'flex justify-between'}>
      <span className={strong ? 'text-ink-2' : 'text-mute'}>{label}</span>
      <span className={strong ? 'font-mono text-accent-ink' : 'font-mono text-ink'}>{value}</span>
    </div>
  )
}

function BillCheckBody({ check }: { check: BillCheck }) {
  const badge = BILL_CHECK_BADGE[check.status]
  const signed = (v: number) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${formatInr(Math.abs(v))}`
  return (
    <div className="flex flex-col gap-3 text-[12px]">
      <Badge tone={badge.tone} dot className="w-fit">
        {badge.label}
      </Badge>
      <p className="text-ink-2">{check.message}</p>
      {check.period_from && check.period_to && (
        <Row label="Bill period" value={`${formatDay(check.period_from)} – ${formatDay(check.period_to)}`} />
      )}
      {check.expected_amount_inr != null && (
        <Row label="Expected from your meter" value={formatInr(check.expected_amount_inr)} />
      )}
      {check.bill_amount_inr != null && <Row label="On the bill" value={formatInr(check.bill_amount_inr)} />}
      {check.difference_inr != null && <Row label="Difference" value={signed(check.difference_inr)} strong />}
      {check.meter_import_kwh != null && (
        <Row
          label="Meter import / export"
          value={`${Math.round(check.meter_import_kwh)} / ${Math.round(check.meter_export_kwh ?? 0)} kWh`}
        />
      )}
      {check.explanations.length > 0 && (
        <ul className="list-disc space-y-1 pl-4 text-[11px] text-mute">
          {check.explanations.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      )}
    </div>
  )
}

function NetMeteringBody({ data }: { data: NetMetering }) {
  const view = netMeteringView(data)
  if (view.kind === 'not_applicable') return <p className="text-[12px] text-mute">{view.message}</p>
  return (
    <div className="flex flex-col gap-3 text-[12px]">
      <div className="grid grid-cols-2 gap-3">
        <div>
          <div className="text-[10px] text-mute uppercase">Banked now</div>
          <div className="font-mono text-[22px] text-ink">
            {view.bankedNow} <span className="text-[12px] text-mute">units</span>
          </div>
        </div>
        <div>
          <div className="text-[10px] text-mute uppercase">Value at settlement</div>
          <div className="font-mono text-[22px] text-ink">{view.value}</div>
          <div className="text-[10px] text-mute">{view.valueFooter}</div>
        </div>
      </div>
      <div className="text-[11px] text-ink-2">{view.cycleLabel}</div>
      {view.rows.map((row) => (
        <Row key={row.label} label={row.label} value={row.value} />
      ))}
      {view.coverage && <p className="text-[11px] text-mute">{view.coverage}</p>}
      {view.notes.length > 0 && (
        <details className="text-[11px] text-mute">
          <summary className="cursor-pointer text-ink-2">How this is worked out</summary>
          <ul className="mt-2 list-disc space-y-1 pl-4">
            {view.notes.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </details>
      )}
    </div>
  )
}

export default function BillsPage() {
  const { data: docs, isPending, isError, error, refetch } = useDocuments()
  const { data: summary } = useOnboardingSummary()
  const bills = docs?.filter((doc) => doc.doc_type === 'electricity_bill') ?? []
  const latest = bills.find((doc) => doc.bill?.amount_inr != null)
  const grid = summary?.grid
  const newest = bills[0]
  const check = useBillCheck(newest?.id)
  const bank = useNetMetering()
  // A home without a grid tariff has nothing to bank: hide the card rather than explain an empty one.
  const showBank = !(bank.data && !bank.data.applicable && bank.data.settlement_mode == null)
  const tod = grid ? keyTodWindow(grid) : null
  const exported = grid ? exportTile(grid) : null
  const energy = grid ? energyTile(grid) : null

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
          <Card title="Bill check" action={newest ? <span className="text-[10px] text-mute">{newest.title}</span> : undefined}>
            {!newest ? (
              <p className="text-[12px] text-mute">
                Upload a bill and Volta compares it with what your meter recorded, priced on your tariff settings.
              </p>
            ) : check.isPending ? (
              <Skeleton className="h-32 w-full" />
            ) : check.isError ? (
              <ErrorState message={errorMessage(check.error)} onRetry={() => void check.refetch()} />
            ) : (
              <BillCheckBody check={check.data} />
            )}
          </Card>
        </div>
        {showBank && (
          <Card
            title="Net-metering bank"
            action={<span className="text-[10px] text-mute">Units carried forward</span>}
          >
            {bank.isPending ? (
              <Skeleton className="h-32 w-full" />
            ) : bank.isError ? (
              <ErrorState message={errorMessage(bank.error)} onRetry={() => void bank.refetch()} />
            ) : (
              <NetMeteringBody data={bank.data} />
            )}
          </Card>
        )}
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
        <div className={`grid grid-cols-2 gap-[14px] ${tod ? 'xl:grid-cols-4' : 'xl:grid-cols-3'}`}>
          <StatTile label="Energy charge" value={energy?.value ?? '—'} unit="/unit" footerTone="muted" footer={energy?.footer} />
          <StatTile
            label={exported?.label ?? 'Export credit'}
            value={exported?.value ?? '—'}
            unit={exported?.unit}
            footerTone="muted"
            footer={exported?.footer}
          />
          <StatTile
            label="Sanctioned load"
            value={grid?.sanctioned_load_kw ?? '—'}
            unit="kW"
            footerTone="muted"
            footer={grid?.discom ?? undefined}
          />
          {tod && <StatTile label={tod.title} value={tod.window} footer={tod.footer} footerTone="muted" />}
        </div>
      </div>
    </>
  )
}
