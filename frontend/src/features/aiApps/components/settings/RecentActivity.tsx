import { useState } from 'react'
import type { McpActivity } from '@/api/endpoints/mcp'
import { errorMessage } from '@/api/errors'
import { Badge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { Segmented } from '@/components/app/Choice'
import { EmptyState, ErrorState, Skeleton } from '@/components/app/States'
import { useHousehold } from '@/features/household/useHousehold'
import { useMcpActivity } from '../../queries'
import { activityHousehold, formatDateTime, outcomeBadge, toolLabel, type ActivityScope } from '../../view'

const SCOPE_OPTIONS = [
  { value: 'active', label: 'This home' },
  { value: 'all', label: 'All homes' },
] as const satisfies readonly { value: ActivityScope; label: string }[]

function ActivityRow({ call, homeName }: { call: McpActivity; homeName?: string }) {
  const badge = outcomeBadge(call.outcome)
  return (
    <li className="grid grid-cols-[1fr_auto] items-start gap-x-3 gap-y-1 py-2.5">
      <p className="min-w-0 text-[13px] text-ink">
        {toolLabel(call.tool)}
        <span className="text-ink-2"> · {call.client_name?.trim() || call.client_id}</span>
      </p>
      <Badge tone={badge.tone} className="justify-self-end">
        {badge.label}
      </Badge>
      <p className="col-span-2 text-[11px] text-mute">
        <time dateTime={call.created_at}>{formatDateTime(call.created_at)}</time>
        {homeName && <> · {homeName}</>}
      </p>
    </li>
  )
}

/** The last calls connected apps made, for the active home or every home. */
export function RecentActivity({ homeNames }: { homeNames: ReadonlyMap<string, string> }) {
  const activeHouseholdId = useHousehold()
  const [scope, setScope] = useState<ActivityScope>('active')
  const activity = useMcpActivity(activityHousehold(scope, activeHouseholdId))

  return (
    <Card
      title="Recent activity"
      action={
        <Segmented label="Show activity for" value={scope} options={SCOPE_OPTIONS} onChange={setScope} />
      }
    >
      {activity.isPending ? (
        <div className="flex flex-col gap-2" role="status" aria-label="Loading recent activity">
          <Skeleton className="h-10 w-full" />
          <Skeleton className="h-10 w-full" />
          <Skeleton className="h-10 w-full" />
        </div>
      ) : activity.isError ? (
        <ErrorState
          message={errorMessage(activity.error, 'We couldn’t load recent activity.')}
          onRetry={() => void activity.refetch()}
        />
      ) : !activity.data.length ? (
        <EmptyState title="No activity yet" body="Calls from connected apps appear here." />
      ) : (
        <ul className="-my-2.5 divide-y divide-line">
          {activity.data.map((call) => (
            <ActivityRow
              key={call.id}
              call={call}
              homeName={scope === 'all' ? homeNames.get(call.household_id) : undefined}
            />
          ))}
        </ul>
      )}
    </Card>
  )
}
