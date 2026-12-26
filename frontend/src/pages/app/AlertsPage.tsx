import { useState } from 'react'
import { Link } from 'react-router'
import type { FeedCategory, FeedNotification } from '@/api/endpoints/notificationPrefs'
import { errorMessage } from '@/api/errors'
import { Badge, type BadgeTone } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { PageHeader } from '@/components/app/PageHeader'
import { EmptyState, ErrorState, Skeleton, Spinner } from '@/components/app/States'
import { StatTile } from '@/components/app/StatTile'
import { Button } from '@/components/ui/Button'
import { CheckIcon, RefreshIcon } from '@/components/ui/icons'
import { isGridDown } from '@/features/alerts/grid'
import { SOURCE_LABEL, dataSources, onlineCount, type SourceState } from '@/features/alerts/health'
import { useAlertFeed, useMarkAllRead, useNotificationSummary } from '@/features/alerts/prefsQueries'
import { useNotificationMutations } from '@/features/alerts/queries'
import { useSolarConnection } from '@/features/connection/queries'
import { useEnergyProfile, useLiveEnergy } from '@/features/energy/queries'
import { isDemoSource } from '@/features/energy/reported'
import { hasGrid, systemKind } from '@/features/energy/systemView'
import { formatTime } from '@/lib/dates'
import { cn } from '@/lib/cn'

const SEVERITY: Record<FeedNotification['priority'], { label: string; border: string; tone: BadgeTone }> = {
  critical: { label: 'High', border: 'border-l-danger', tone: 'red' },
  warning: { label: 'Medium', border: 'border-l-volta', tone: 'orange' },
  info: { label: 'Low', border: 'border-l-silver', tone: 'neutral' },
}

/** A device action proposed (in chat or by an MCP assistant) and waiting for the user; `ref_id` is the proposal. */
const ACTION_WAITING_KIND = 'action_waiting_confirmation'

const SOURCE_TONE: Record<SourceState, BadgeTone> = { ok: 'green', stale: 'orange', fault: 'red', absent: 'neutral' }

export default function AlertsPage() {
  const { scan } = useNotificationMutations()
  const { data: summary } = useNotificationSummary()
  const { data: live } = useLiveEnergy()
  const { data: profile } = useEnergyProfile()
  // A real inverter is judged against its own poll interval, not the simulator's.
  const { data: connection } = useSolarConnection(!!live && !isDemoSource(live.data_source))
  const kind = systemKind(profile)
  const sources = dataSources(live, {
    batteryPresent: profile ? profile.battery_present : null,
    gridConnected: kind ? hasGrid(kind) : null,
    pollIntervalS: connection?.poll_interval_s ?? null,
  })
  const { online, total } = onlineCount(sources)
  const unread = summary?.unread_alerts ?? 0
  const balanceOk = live?.energy_balance_valid

  return (
    <>
      <PageHeader
        title="Alerts & system health"
        subtitle="Volta checks your system every minute and tells you when something needs attention."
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
        {isGridDown(live) && (
          <Link
            to="/app/alerts/outage"
            className="rounded-[12px] border border-danger/40 bg-danger/10 px-4 py-3 text-[13px] text-ink hover:border-danger"
          >
            Power cut in progress. See what your system can run →
          </Link>
        )}
        <div className="grid gap-[14px] sm:grid-cols-3">
          <StatTile
            label="Unread alerts"
            value={summary ? unread : '—'}
            footer={unread ? 'Needs your attention' : 'All clear'}
            footerTone={unread ? 'orange' : 'green'}
          />
          <StatTile
            label="Data sources online"
            value={live ? `${online}/${total}` : '—'}
            footer="Fresh readings in the last 5 minutes"
            footerTone={online === total ? 'green' : 'orange'}
          />
          <StatTile
            label="Energy balance"
            value={live ? (balanceOk ? 'Pass' : 'Fail') : '—'}
            footer={
              live
                ? `Error ${Math.abs(live.energy_balance_error_kw).toFixed(3)} kW`
                : 'Waiting for a reading'
            }
            footerTone={live && !balanceOk ? 'red' : 'muted'}
          />
        </div>
        <div className="grid gap-[14px] lg:grid-cols-[1.1fr_0.9fr]">
          <FeedCard category="alert" title="Alerts" />
          <div className="flex flex-col gap-[14px]">
            <Card title="Data source health">
              <ul className="divide-y divide-line">
                {sources.map((source) => (
                  <li key={source.name} className="flex items-center justify-between gap-3 py-2.5 text-[12px]">
                    <span className="text-ink">
                      {source.name}
                      {source.detail && <span className="ml-2 text-mute">{source.detail}</span>}
                    </span>
                    <Badge tone={SOURCE_TONE[source.state]} dot={source.state !== 'absent'}>
                      {SOURCE_LABEL[source.state]}
                    </Badge>
                  </li>
                ))}
              </ul>
            </Card>
            <Card
              title="Energy balance check"
              action={
                live && <Badge tone={balanceOk ? 'green' : 'red'}>{balanceOk ? 'Passed' : 'Failed'}</Badge>
              }
            >
              <p className="text-[12px] text-ink-2">
                Every reading, Volta checks that solar + grid + battery adds up to your home's use. A failed check
                means a meter is reading wrong, so treat the numbers with care until it passes again.
              </p>
              <Link to="/app/alerts/outage" className="mt-3 inline-block text-[12px] text-accent-ink hover:underline">
                What runs during a power cut →
              </Link>
            </Card>
          </div>
        </div>
        <FeedCard category="update" title="Updates" />
      </div>
    </>
  )
}

function FeedCard({ category, title }: { category: FeedCategory; title: string }) {
  const feed = useAlertFeed(category)
  const { markRead } = useNotificationMutations()
  const markAll = useMarkAllRead()
  const [showRead, setShowRead] = useState(category === 'update')
  const items = feed.data?.pages.flat() ?? []
  const unread = items.filter((n) => !n.read)
  const visible = showRead ? items : unread

  return (
    <Card
      title={title}
      action={
        unread.length > 0 && (
          <button
            type="button"
            onClick={() => markAll.mutate(category)}
            disabled={markAll.isPending}
            className="text-[12px] text-ink-2 hover:text-ink disabled:opacity-50"
          >
            Mark all read
          </button>
        )
      }
    >
      {feed.isPending ? (
        <Skeleton className="h-32 w-full" />
      ) : feed.isError ? (
        <ErrorState message={errorMessage(feed.error)} onRetry={() => void feed.refetch()} />
      ) : !visible.length ? (
        <EmptyState
          icon={<CheckIcon />}
          title={category === 'alert' ? 'No unread alerts. Your system is healthy.' : 'No updates yet.'}
        />
      ) : (
        <ul className="flex flex-col gap-2.5">
          {visible.map((alert) => {
            const severity = SEVERITY[alert.priority]
            return (
              <li
                key={alert.id}
                className={cn(
                  'rounded-[12px] border border-line border-l-[3px] bg-field/40 p-3.5',
                  category === 'alert' ? severity.border : 'border-l-silver',
                  alert.read && 'opacity-60',
                )}
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="flex items-center gap-2 text-[13px] font-semibold text-ink">
                      {alert.title}
                      {category === 'alert' && <Badge tone={severity.tone}>{severity.label}</Badge>}
                    </p>
                    <p className="mt-1 text-[12px] text-ink-2">{alert.body}</p>
                  </div>
                  <span className="shrink-0 font-mono text-[10px] text-mute">{formatTime(alert.created_at)}</span>
                </div>
                <div className="mt-2 flex gap-3 text-[12px]">
                  {alert.kind === ACTION_WAITING_KIND ? (
                    <Link to="/app/actions" className="font-medium text-accent-ink hover:underline">
                      Review
                      <span className="sr-only"> the action waiting for confirmation</span>
                    </Link>
                  ) : category === 'alert' && (
                    <Link
                      to={`/app/suryaa?q=${encodeURIComponent(`Why: ${alert.title}`)}`}
                      className="text-accent-ink hover:underline"
                    >
                      Ask Suryaa why
                    </Link>
                  )}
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
      <div className="mt-3 flex items-center justify-between text-[12px]">
        {category === 'alert' ? (
          <button type="button" onClick={() => setShowRead((v) => !v)} className="text-ink-2 hover:text-ink">
            {showRead ? 'Hide read alerts' : 'Show read alerts too'}
          </button>
        ) : (
          <span />
        )}
        {feed.hasNextPage && (
          <button
            type="button"
            onClick={() => void feed.fetchNextPage()}
            disabled={feed.isFetchingNextPage}
            className="text-ink-2 hover:text-ink disabled:opacity-50"
          >
            {feed.isFetchingNextPage ? 'Loading…' : 'Show older'}
          </button>
        )}
      </div>
    </Card>
  )
}
