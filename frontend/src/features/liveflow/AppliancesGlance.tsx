import { memo } from 'react'
import { Link } from 'react-router'
import { Badge } from '@/components/app/Badge'
import { anySimulated, applianceStatus, type ApplianceRow } from '@/features/energy/flowView'
import { ACTIVITY_DOT, APPLIANCES_HREF, activityOf } from '@/features/liveflow/appliances'
import { formatKw } from '@/features/energy/systemView'
import { cn } from '@/lib/cn'

/** Running devices first, then standby, then the rest, so the strip leads with what is drawing power. */
const ORDER = { on: 0, standby: 1, off: 2, none: 3 } as const

/**
 * A one-line view of every appliance for the Overview: what is on right now, with a link to the full list on Live
 * Flow. Renders nothing for a home with no appliances.
 */
export const AppliancesGlance = memo(function AppliancesGlance({ rows }: { rows: ApplianceRow[] }) {
  if (!rows.length) return null
  const sorted = [...rows].sort((a, b) => ORDER[activityOf(a)] - ORDER[activityOf(b)])
  const on = rows.filter((row) => activityOf(row) === 'on').length
  return (
    <section
      aria-label="Your appliances"
      className="app-card flex flex-col gap-2.5 px-4 py-3 text-[12px] sm:flex-row sm:items-center sm:justify-between"
    >
      <div className="flex min-w-0 flex-col gap-2 sm:flex-row sm:items-center sm:gap-4">
        <p className="flex shrink-0 items-center gap-2">
          <span className="text-[10px] tracking-[0.08em] text-mute uppercase">Appliances</span>
          <span className="font-medium text-ink">
            {on} of {rows.length} on
          </span>
          {anySimulated(rows) && <Badge tone="yellow">Simulated</Badge>}
        </p>
        <ul className="flex min-w-0 flex-wrap gap-1.5" aria-label="Appliance status">
          {sorted.map((row) => {
            const activity = activityOf(row)
            return (
              <li
                key={row.id}
                className={cn(
                  'flex items-center gap-1.5 rounded-full border px-2.5 py-1',
                  activity === 'on' ? 'border-success/35 bg-success/10' : 'border-line bg-surface-2/50',
                )}
              >
                <span className={cn('size-1.5 shrink-0 rounded-full', ACTIVITY_DOT[activity])} aria-hidden />
                <span className="text-ink">{row.name}</span>
                <span className={cn('font-mono text-[11px]', activity === 'on' ? 'text-success-ink' : 'text-mute')}>
                  {applianceStatus(row.state, formatKw)}
                </span>
              </li>
            )
          })}
        </ul>
      </div>
      <Link
        to={APPLIANCES_HREF}
        className="shrink-0 text-[12px] font-medium text-accent-ink underline-offset-2 hover:underline"
      >
        All appliances →
      </Link>
    </section>
  )
})
