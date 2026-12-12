import { errorMessage } from '@/api/errors'
import { Badge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { PageHeader } from '@/components/app/PageHeader'
import { EmptyState, ErrorState, Skeleton } from '@/components/app/States'
import { StatTile } from '@/components/app/StatTile'
import { Button } from '@/components/ui/Button'
import { CheckIcon } from '@/components/ui/icons'
import {
  HISTORY_DAYS,
  SNOOZE_HOURS,
  useRecommendationHistory,
  useSnoozeRecommendation,
} from '@/features/recommendations/historyQueries'
import { decisionLabel, impactTier, isOpen } from '@/features/recommendations/impact'
import { useRecommendationAction, useRecommendations } from '@/features/recommendations/queries'
import { formatDay } from '@/lib/dates'
import { formatInr, formatNumber } from '@/lib/format'

function HistoryCard() {
  const { data, isPending, isError, error, refetch } = useRecommendationHistory()
  return (
    <Card title={`History · last ${HISTORY_DAYS} days`}>
      {isPending ? (
        <Skeleton className="h-24 w-full" />
      ) : isError ? (
        <ErrorState message={errorMessage(error)} onRetry={() => void refetch()} />
      ) : !data.items.length ? (
        <EmptyState title="Nothing yet" body="Suggestions you accept or dismiss will show up here." />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[480px] text-[12px]">
            <thead>
              <tr className="text-left text-[10px] text-mute uppercase">
                <th className="pb-2 font-normal">Recommendation</th>
                <th className="pb-2 font-normal">Date</th>
                <th className="pb-2 font-normal">Status</th>
                <th className="pb-2 text-right font-normal">Estimated</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {data.items.map((row) => (
                <tr key={row.id}>
                  <td className="py-2.5 text-ink">{row.title}</td>
                  <td className="py-2.5 text-ink-2">{formatDay(row.acted_at ?? row.dismissed_at ?? row.created_at)}</td>
                  <td className="py-2.5">
                    <Badge tone={row.status === 'acted' ? 'green' : 'neutral'}>{decisionLabel(row.status)}</Badge>
                  </td>
                  <td className="py-2.5 text-right font-mono text-ink-2">
                    {row.impact.savings_inr != null
                      ? `~${formatInr(row.impact.savings_inr)}`
                      : row.impact.energy_kwh != null
                        ? `${formatNumber(row.impact.energy_kwh)} kWh`
                        : '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  )
}

export default function RecommendationsPage() {
  const { data, isPending, isError, error, refetch } = useRecommendations()
  const history = useRecommendationHistory()
  const act = useRecommendationAction()
  const snooze = useSnoozeRecommendation()
  const open = (data ?? []).filter(isOpen)
  const potential = open.reduce((sum, item) => sum + (item.impact.savings_inr ?? 0), 0)
  const busy = act.isPending || snooze.isPending
  const actionError = act.error ?? snooze.error

  return (
    <>
      <PageHeader title="Recommendations" subtitle="What Suryaa suggests, why, and what it’s worth." />
      <div className="flex flex-col gap-[14px]">
        <div className="grid gap-[14px] sm:grid-cols-2">
          <StatTile
            label="Potential today"
            value={formatInr(potential)}
            footer={`${open.length} open suggestion${open.length === 1 ? '' : 's'} · estimate`}
            footerTone="muted"
          />
          <StatTile
            label="Accepted"
            value={history.data ? history.data.acted_count : '—'}
            footer={`Last ${HISTORY_DAYS} days`}
            footerTone="muted"
          />
        </div>
        {actionError && <p role="alert" className="text-[12px] text-danger-ink">{errorMessage(actionError)}</p>}
        {isPending ? (
          <Skeleton className="h-40 w-full rounded-[16px]" />
        ) : isError ? (
          <ErrorState message={errorMessage(error)} onRetry={() => void refetch()} />
        ) : !open.length ? (
          <Card>
            <EmptyState
              icon={<CheckIcon />}
              title="All caught up"
              body="No suggestions right now. Suryaa will let you know when it spots a saving."
            />
          </Card>
        ) : (
          <div className="grid gap-[14px] lg:grid-cols-2">
            {open.map((item) => {
              const tier = impactTier(item.impact)
              return (
                <Card key={item.id} title={item.title} action={tier && <Badge tone={tier.tone}>{tier.label}</Badge>}>
                  <p className="text-[12px] leading-relaxed text-ink-2">{item.body}</p>
                  <dl className="mt-4 grid grid-cols-2 gap-3 rounded-[12px] bg-field/60 p-3 text-[12px]">
                    <div>
                      <dt className="text-[10px] text-mute uppercase">Estimated saving</dt>
                      <dd className="font-mono text-[16px] text-success-ink">
                        {item.impact.savings_inr != null ? `~${formatInr(item.impact.savings_inr)}` : '—'}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[10px] text-mute uppercase">Energy</dt>
                      <dd className="font-mono text-[16px] text-ink">
                        {item.impact.energy_kwh != null ? `${formatNumber(item.impact.energy_kwh)} kWh` : '—'}
                      </dd>
                    </div>
                  </dl>
                  {(item.impact.basis || item.impact.unverified) && (
                    <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-mute">
                      {item.impact.unverified && <Badge tone="neutral">Estimate · illustrative tariff</Badge>}
                      {item.impact.basis && <span>Based on the {item.impact.basis}.</span>}
                    </div>
                  )}
                  <div className="mt-4 flex flex-wrap gap-2">
                    <Button size="xs" disabled={busy} onClick={() => act.mutate({ id: item.id, action: 'acted' })}>
                      Accept
                    </Button>
                    <Button
                      size="xs"
                      variant="subtle"
                      disabled={busy}
                      title={`Hide this for ${SNOOZE_HOURS} hours`}
                      onClick={() => snooze.mutate(item.id)}
                    >
                      Remind me later
                    </Button>
                    <Button
                      size="xs"
                      variant="ghost"
                      disabled={busy}
                      onClick={() => act.mutate({ id: item.id, action: 'dismiss' })}
                    >
                      Dismiss
                    </Button>
                  </div>
                </Card>
              )
            })}
          </div>
        )}
        <HistoryCard />
      </div>
    </>
  )
}
