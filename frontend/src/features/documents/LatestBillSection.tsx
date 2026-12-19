import type { Ref } from 'react'
import type { KnowledgeDocument } from '@/api/endpoints/knowledge'
import { StatTile } from '@/components/app/StatTile'
import { BillCheckCard } from '@/features/billing/components/BillCheckCard'
import { NetMeteringCard } from '@/features/billing/components/NetMeteringCard'
import { isNetMeteringShown } from '@/features/billing/netMeteringView'
import { useNetMetering } from '@/features/billing/queries'
import { formatDay } from '@/lib/dates'
import { formatInr } from '@/lib/format'
import { checkedBill, latestReadBill } from './library'

type LatestBillSectionProps = {
  /** The home's bills, newest first; the section is only shown when there is at least one. */
  bills: KnowledgeDocument[]
  selectedBillId: string | null
  onShowLatest: () => void
  billCheckRef?: Ref<HTMLElement>
}

/** Headline figures from the newest bill, the Bill check and the net-metering bank. */
export function LatestBillSection({
  bills,
  selectedBillId,
  onShowLatest,
  billCheckRef,
}: LatestBillSectionProps) {
  const latest = latestReadBill(bills)
  const checked = checkedBill(bills, selectedBillId)
  const bank = useNetMetering()
  const bankShown = isNetMeteringShown(bank.data)

  return (
    <section aria-labelledby="latest-bill-heading" className="flex flex-col gap-3">
      <h2 id="latest-bill-heading" className="text-[13px] font-semibold text-ink">
        Your latest bill
      </h2>
      <div className="grid grid-cols-2 gap-[14px] sm:grid-cols-3">
        <StatTile
          label="Last bill"
          value={latest?.bill?.amount_inr != null ? formatInr(latest.bill.amount_inr) : '—'}
          footer={latest ? formatDay(latest.created_at) : 'Amount not read from your bills yet'}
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
          className="col-span-2 sm:col-span-1"
          label="Bills on file"
          value={bills.length}
          footer="Private to your household"
          footerTone="muted"
        />
      </div>
      <div className={bankShown ? 'grid items-start gap-[14px] lg:grid-cols-2' : 'grid gap-[14px]'}>
        {checked && (
          <BillCheckCard
            ref={billCheckRef}
            bill={checked.bill}
            isLatest={checked.isLatest}
            onShowLatest={onShowLatest}
          />
        )}
        <NetMeteringCard />
      </div>
    </section>
  )
}
