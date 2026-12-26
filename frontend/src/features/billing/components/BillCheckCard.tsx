import type { Ref } from 'react'
import type { BillCheck } from '@/api/endpoints/billing'
import type { KnowledgeDocument } from '@/api/endpoints/knowledge'
import { errorMessage } from '@/api/errors'
import { Badge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { ErrorState, Skeleton } from '@/components/app/States'
import { formatDay } from '@/lib/dates'
import { formatInr } from '@/lib/format'
import { BILL_CHECK_BADGE } from '../billView'
import { useBillCheck } from '../queries'
import { DetailRow } from './DetailRow'

const signedInr = (v: number) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${formatInr(Math.abs(v))}`

function BillCheckBody({ check }: { check: BillCheck }) {
  const badge = BILL_CHECK_BADGE[check.status]
  return (
    <div className="flex flex-col gap-3 text-[12px]">
      <Badge tone={badge.tone} dot className="w-fit">
        {badge.label}
      </Badge>
      <p className="text-ink-2">{check.message}</p>
      {check.period_from && check.period_to && (
        <DetailRow
          label="Bill period"
          value={`${formatDay(check.period_from)} to ${formatDay(check.period_to)}`}
        />
      )}
      {check.expected_amount_inr != null && (
        <DetailRow label="Expected from your meter" value={formatInr(check.expected_amount_inr)} />
      )}
      {check.bill_amount_inr != null && (
        <DetailRow label="On the bill" value={formatInr(check.bill_amount_inr)} />
      )}
      {check.difference_inr != null && (
        <DetailRow label="Difference" value={signedInr(check.difference_inr)} strong />
      )}
      {check.meter_import_kwh != null && (
        <DetailRow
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

type BillCheckCardProps = {
  bill: Pick<KnowledgeDocument, 'id' | 'title'>
  /** False when the homeowner picked an older bill; the card then offers a way back to the newest. */
  isLatest: boolean
  onShowLatest: () => void
  ref?: Ref<HTMLElement>
}

/** Compares one bill with what the meter recorded, priced on the home's tariff settings. */
export function BillCheckCard({ bill, isLatest, onShowLatest, ref }: BillCheckCardProps) {
  const check = useBillCheck(bill.id)
  return (
    <Card
      ref={ref}
      id="bill-check"
      tabIndex={-1}
      title="Bill check"
      titleAs="h3"
      className="scroll-mt-20 outline-none"
    >
      <p
        className="mb-3 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-mute"
        aria-live="polite"
      >
        <span>
          {isLatest ? 'Latest bill: ' : 'Checking: '}
          <span className="text-ink-2">{bill.title}</span>
        </span>
        {!isLatest && (
          <>
            <span aria-hidden>·</span>
            <button
              type="button"
              onClick={onShowLatest}
              className="min-h-6 text-accent-ink underline-offset-2 hover:underline"
            >
              Show latest
            </button>
          </>
        )}
      </p>
      {check.isPending ? (
        <Skeleton className="h-32 w-full" />
      ) : check.isError ? (
        <ErrorState message={errorMessage(check.error)} onRetry={() => void check.refetch()} />
      ) : (
        <BillCheckBody check={check.data} />
      )}
    </Card>
  )
}
