import { Link } from 'react-router'
import type { LiveEnergy } from '@/api/endpoints/energy'
import { Badge } from '@/components/app/Badge'
import { AlertIcon } from '@/components/ui/icons'
import { useLiveEnergy } from '@/features/energy/queries'
import { useNow } from '@/hooks/useNow'
import { useSolarConnection } from './queries'
import { CONNECTION_PATH, needsReconnect, reconnectMessage, sourceChip } from './view'

const selectSource = (live: LiveEnergy) => ({ data_source: live.data_source, timestamp: live.timestamp })

/** "Demo data" (links to the connection settings) or "Live from SolarEdge · updated 2 min ago". */
export function DataSourceChip() {
  const now = useNow(30_000)
  const { data: live } = useLiveEnergy(selectSource)
  const { data: connection } = useSolarConnection()
  const chip = sourceChip(live, connection, now)
  if (!chip) return null
  if (chip.kind === 'demo')
    return (
      <Link
        to={CONNECTION_PATH}
        title="These figures come from Volta’s simulator. Connect your inverter to see your real data."
        className="rounded-full focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-volta"
      >
        <Badge tone="yellow">Demo data</Badge>
      </Link>
    )
  return <Badge tone="neutral">{chip.text}</Badge>
}

/** Shown on the dashboard when the inverter connection failed: the figures may be old until the owner reconnects. */
export function ReconnectAlert() {
  const { data: connection } = useSolarConnection()
  if (!connection || !needsReconnect(connection.status)) return null
  return (
    <div
      role="alert"
      className="mb-[14px] flex flex-wrap items-center justify-between gap-2 rounded-[12px] border border-danger/40 bg-danger/10 px-4 py-3 text-[12px] text-danger-ink"
    >
      <span className="flex items-start gap-2">
        <AlertIcon size={14} className="mt-px shrink-0" aria-hidden />
        {reconnectMessage(connection)}
      </span>
      <Link to={CONNECTION_PATH} className="font-medium underline underline-offset-2">
        Reconnect
      </Link>
    </div>
  )
}
