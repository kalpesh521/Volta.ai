import type { NetMetering } from '@/api/endpoints/billing'
import { errorMessage } from '@/api/errors'
import { Card } from '@/components/app/Card'
import { ErrorState, Skeleton } from '@/components/app/States'
import { isNetMeteringShown, netMeteringView } from '../netMeteringView'
import { useNetMetering } from '../queries'
import { DetailRow } from './DetailRow'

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
        <DetailRow key={row.label} label={row.label} value={row.value} />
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

/** Units carried forward under net metering. Renders nothing for a home that cannot bank units. */
export function NetMeteringCard() {
  const bank = useNetMetering()
  if (!isNetMeteringShown(bank.data)) return null
  return (
    <Card
      title="Net-metering bank"
      titleAs="h3"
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
  )
}
