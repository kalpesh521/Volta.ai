import { Link } from 'react-router'
import type { Notification } from '@/api/endpoints/notifications'
import { errorMessage } from '@/api/errors'
import { Badge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { PageHeader } from '@/components/app/PageHeader'
import { EmptyState, ErrorState, Skeleton, Spinner } from '@/components/app/States'
import { StatTile } from '@/components/app/StatTile'
import { Button } from '@/components/ui/Button'
import { CheckIcon, RefreshIcon } from '@/components/ui/icons'
import { useNotificationMutations, useNotifications } from '@/features/alerts/queries'
import { backupHours, formatHours, isGridDown } from '@/features/energy/derive'
import { useLiveEnergy } from '@/features/energy/queries'
import { useOnboardingSummary } from '@/features/onboarding/queries'
import { formatTime } from '@/lib/dates'
import { cn } from '@/lib/cn'

const SEVERITY: Record<
  Notification['priority'],
  { label: string; border: string; tone: 'red' | 'orange' | 'neutral' }
> = {
  critical: { label: 'High', border: 'border-l-danger', tone: 'red' },
  warning: { label: 'Medium', border: 'border-l-volta', tone: 'orange' },
  info: { label: 'Low', border: 'border-l-silver', tone: 'neutral' },
}

export default function AlertsPage() {
  const { data, isPending, isError, error, refetch } = useNotifications()
  const { scan, markRead } = useNotificationMutations()
  const { data: live } = useLiveEnergy()
  const { data: summary } = useOnboardingSummary()
  const active = data?.filter((n) => !n.read) ?? []
  const devices = live?.devices ?? []
  const sensors = [
    { name: 'Inverter', ok: live?.data_quality !== 'missing' },
    { name: 'Battery', ok: !live?.battery.fault_code },
    { name: 'Grid meter', ok: !!live && !isGridDown(live) },
    { name: 'Weather', ok: !!live?.weather },
    ...devices.slice(0, 4).map((d) => ({ name: d.device_name, ok: d.current_state !== 'offline' })),
  ]
  const online = sensors.filter((s) => s.ok).length
  const hours = backupHours(live, summary?.battery?.reserve_pct, summary?.battery?.battery_capacity_kwh)

  return (
    <>
      <PageHeader
        title="Alerts & system health"
        subtitle="Problems caught before they cost you."
        actions={
          <Button
            size="xs"
            variant="subtle"
            onClick={() => scan.mutate()}
            disabled={scan.isPending}
            icon={scan.isPending ? <Spinner /> : <RefreshIcon size={14} />}
          >
            Check now
          </Button>
        }
      />
      <div className="flex flex-col gap-[14px]">
        <div className="grid gap-[14px] sm:grid-cols-3">
          <StatTile
            label="Active alerts"
            value={active.length}
            footer={active.length ? 'Needs your attention' : 'All clear'}
            footerTone={active.length ? 'orange' : 'green'}
          />
          <StatTile
            label="Sensors online"
            value={`${online}/${sensors.length}`}
            footer="Live data sources"
            footerTone={online === sensors.length ? 'green' : 'orange'}
          />
          <StatTile
            label="Energy balance"
            value={live ? (live.energy_balance_valid ? '100' : '—') : '—'}
            unit="%"
            footer={live?.energy_balance_valid ? 'Sun + grid + battery = home load' : 'Checking'}
          />
        </div>
        <div className="grid gap-[14px] lg:grid-cols-[1.1fr_0.9fr]">
          <Card title="Active alerts">
            {isPending ? (
              <Skeleton className="h-32 w-full" />
            ) : isError ? (
              <ErrorState message={errorMessage(error)} onRetry={() => void refetch()} />
            ) : !data.length ? (
              <EmptyState icon={<CheckIcon />} title="No alerts. Your system is healthy." />
            ) : (
              <ul className="flex flex-col gap-2.5">
                {data.map((alert) => {
                  const severity = SEVERITY[alert.priority]
                  return (
                    <li
                      key={alert.id}
                      className={cn(
                        'rounded-[12px] border border-line border-l-[3px] bg-field/40 p-3.5',
                        severity.border,
                        alert.read && 'opacity-60',
                      )}
                    >
                      <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0">
                          <p className="flex items-center gap-2 text-[13px] font-semibold text-ink">
                            {alert.title}
                            <Badge tone={severity.tone}>{severity.label}</Badge>
                          </p>
                          <p className="mt-1 text-[12px] text-ink-2">{alert.body}</p>
                        </div>
                        <span className="shrink-0 font-mono text-[10px] text-mute">
                          {formatTime(alert.created_at)}
                        </span>
                      </div>
                      <div className="mt-2 flex gap-3 text-[12px]">
                        <Link
                          to={`/app/suryaa?q=${encodeURIComponent(`Why: ${alert.title}`)}`}
                          className="text-accent-ink hover:underline"
                        >
                          Ask Suryaa why
                        </Link>
                        {!alert.read && (
                          <button
                            type="button"
                            onClick={() => markRead.mutate(alert.id)}
                            className="text-ink-2 hover:text-ink"
                          >
                            Mark as read
                          </button>
                        )}
                      </div>
                    </li>
                  )
                })}
              </ul>
            )}
          </Card>
          <Card title="Sensor & data health">
            <ul className="divide-y divide-line">
              {sensors.map((sensor) => (
                <li key={sensor.name} className="flex items-center justify-between py-2.5 text-[12px]">
                  <span className="text-ink">{sensor.name}</span>
                  <Badge tone={sensor.ok ? 'green' : 'orange'} dot>
                    {sensor.ok ? 'Online' : 'Stale'}
                  </Badge>
                </li>
              ))}
            </ul>
          </Card>
        </div>
        <div className="grid gap-[14px] lg:grid-cols-2">
          <Card
            title="Energy balance check"
            action={
              <Badge tone={live?.energy_balance_valid ? 'green' : 'orange'}>
                {live?.energy_balance_valid ? 'Passed' : 'Checking'}
              </Badge>
            }
          >
            <p className="text-[12px] text-ink-2">
              Volta confirms that solar + grid + battery equals your home load every reading, so the numbers
              you see can be trusted.
            </p>
            {live && (
              <p className="mt-3 font-mono text-[12px] text-mute">
                Error margin {Math.abs(live.energy_balance_error_kw).toFixed(3)} kW
              </p>
            )}
          </Card>
          <Card
            title="Outage readiness"
            action={
              <Badge tone={isGridDown(live) ? 'red' : 'green'} dot>
                {isGridDown(live) ? 'Grid down' : 'Grid connected'}
              </Badge>
            }
          >
            <p className="text-[12px] text-ink-2">
              {isGridDown(live)
                ? 'The grid is down. Essential loads are protected first.'
                : 'Grid is connected, no outage detected.'}
            </p>
            <p className="mt-3 font-mono text-[20px] text-ink">{formatHours(hours)}</p>
            <p className="text-[11px] text-mute">Backup above your reserve at the current load</p>
            <Link
              to="/app/alerts/outage"
              className="mt-4 inline-flex h-9 items-center rounded-[9px] border border-line px-3 text-[12px] text-ink hover:border-line-strong"
            >
              Simulate outage →
            </Link>
          </Card>
        </div>
      </div>
    </>
  )
}
