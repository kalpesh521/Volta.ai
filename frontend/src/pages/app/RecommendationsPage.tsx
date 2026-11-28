import { errorMessage } from '@/api/errors'
import { Badge, SampleBadge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { PageHeader } from '@/components/app/PageHeader'
import { EmptyState, ErrorState, Skeleton } from '@/components/app/States'
import { StatTile } from '@/components/app/StatTile'
import { Button } from '@/components/ui/Button'
import { CheckIcon } from '@/components/ui/icons'
import { useRecommendationAction, useRecommendations } from '@/features/recommendations/queries'
import { formatInr } from '@/lib/format'
import { SAMPLE } from '@/mocks'

export default function RecommendationsPage() {
  const { data, isPending, isError, error, refetch } = useRecommendations()
  const act = useRecommendationAction()
  const potential = data?.reduce((sum, item) => sum + (item.impact.savings_inr ?? 0), 0) ?? 0
  const history = SAMPLE.recommendationHistory
  const realised = history.reduce((sum, item) => sum + item.actual, 0)

  return (
    <>
      <PageHeader title="Recommendations" subtitle="What Suryaa suggests, why, and what it’s worth." />
      <div className="flex flex-col gap-[14px]">
        <div className="grid gap-[14px] sm:grid-cols-3">
          <StatTile
            label="Potential today"
            value={formatInr(potential)}
            footer={`${data?.length ?? 0} open suggestions`}
          />
          <StatTile
            label="Accepted"
            value={history.filter((h) => h.status === 'Acted').length}
            unit={`of ${history.length}`}
            footer="Last 30 days · sample"
            footerTone="muted"
          />
          <StatTile
            label="Realised savings"
            value={formatInr(realised)}
            footer="Last 30 days · sample"
            footerTone="muted"
          />
        </div>
        {isPending ? (
          <Skeleton className="h-40 w-full rounded-[16px]" />
        ) : isError ? (
          <ErrorState message={errorMessage(error)} onRetry={() => void refetch()} />
        ) : !data.length ? (
          <Card>
            <EmptyState
              icon={<CheckIcon />}
              title="All caught up"
              body="No suggestions right now. Suryaa will let you know when it spots a saving."
            />
          </Card>
        ) : (
          <div className="grid gap-[14px] lg:grid-cols-2">
            {data.map((item) => (
              <Card
                key={item.id}
                title={item.title}
                action={
                  <Badge tone={item.rank <= 1 ? 'orange' : 'yellow'}>
                    {item.rank <= 1 ? 'High impact' : 'Medium impact'}
                  </Badge>
                }
              >
                <p className="text-[12px] leading-relaxed text-ink-2">{item.narration ?? item.body}</p>
                <dl className="mt-4 grid grid-cols-2 gap-3 rounded-[12px] bg-field/60 p-3 text-[12px]">
                  <div>
                    <dt className="text-[10px] text-mute uppercase">Estimated saving</dt>
                    <dd className="font-mono text-[16px] text-success">
                      {item.impact.savings_inr != null ? `~${formatInr(item.impact.savings_inr)}` : '—'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[10px] text-mute uppercase">Energy</dt>
                    <dd className="font-mono text-[16px] text-ink">
                      {item.impact.energy_kwh != null ? `${item.impact.energy_kwh} kWh` : '—'}
                    </dd>
                  </div>
                </dl>
                <div className="mt-4 flex flex-wrap gap-2">
                  <Button
                    size="xs"
                    disabled={act.isPending}
                    onClick={() => act.mutate({ id: item.id, action: 'acted' })}
                  >
                    Accept
                  </Button>
                  <Button
                    size="xs"
                    variant="subtle"
                    disabled={act.isPending}
                    onClick={() => act.mutate({ id: item.id, action: 'seen' })}
                  >
                    Remind me later
                  </Button>
                  <Button
                    size="xs"
                    variant="ghost"
                    disabled={act.isPending}
                    onClick={() => act.mutate({ id: item.id, action: 'dismiss' })}
                  >
                    Dismiss
                  </Button>
                </div>
              </Card>
            ))}
          </div>
        )}
        <Card title="History" action={<SampleBadge />}>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[520px] text-[12px]">
              <thead>
                <tr className="text-left text-[10px] text-mute uppercase">
                  <th className="pb-2 font-normal">Recommendation</th>
                  <th className="pb-2 font-normal">Date</th>
                  <th className="pb-2 font-normal">Status</th>
                  <th className="pb-2 text-right font-normal">Estimated</th>
                  <th className="pb-2 text-right font-normal">Actual</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {history.map((row) => (
                  <tr key={row.title}>
                    <td className="py-2.5 text-ink">{row.title}</td>
                    <td className="py-2.5 text-ink-2">{row.date}</td>
                    <td className="py-2.5">
                      <Badge tone={row.status === 'Acted' ? 'green' : 'neutral'}>{row.status}</Badge>
                    </td>
                    <td className="py-2.5 text-right font-mono text-ink-2">{formatInr(row.estimated)}</td>
                    <td className="py-2.5 text-right font-mono text-ink">{formatInr(row.actual)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>
    </>
  )
}
