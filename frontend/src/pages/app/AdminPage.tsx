import { errorMessage } from '@/api/errors'
import { Badge, SampleBadge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { PageHeader } from '@/components/app/PageHeader'
import { Skeleton } from '@/components/app/States'
import { StatTile } from '@/components/app/StatTile'
import { Toggle } from '@/components/ui/Toggle'
import { usePlatform, useReadiness, useSetFlag } from '@/features/admin/queries'
import { formatInr } from '@/lib/format'
import { SAMPLE } from '@/mocks'

const flagEnabled = (value: unknown) =>
  typeof value === 'boolean' ? value : !!(value as { enabled?: boolean } | null)?.enabled

export default function AdminPage() {
  const { data: platform, isPending } = usePlatform()
  const { data: ready } = useReadiness()
  const setFlag = useSetFlag()
  const tiles = SAMPLE.adminTiles
  const components = ready ? Object.entries(ready).filter(([key]) => key !== 'status') : []

  return (
    <>
      <PageHeader
        eyebrow="Volta operations"
        title="Platform monitoring"
        subtitle="Health, AI usage and kill switches."
        actions={
          <Badge tone={ready?.status === 'ok' ? 'green' : 'orange'} dot>
            {ready?.status ?? 'checking'}
          </Badge>
        }
      />
      <div className="flex flex-col gap-[14px]">
        <div className="grid grid-cols-2 gap-[14px] xl:grid-cols-4">
          <StatTile
            label="Active homes"
            value={tiles.activeHomes.toLocaleString('en-IN')}
            footer="Sample"
            footerTone="muted"
          />
          <StatTile
            label="Live data rate"
            value={tiles.liveDataRate}
            unit="%"
            footer="Sample"
            footerTone="muted"
          />
          <StatTile
            label="AI questions today"
            value={tiles.aiQuestions.toLocaleString('en-IN')}
            footer="Sample"
            footerTone="muted"
          />
          <StatTile
            label="AI cost today"
            value={formatInr(tiles.aiCostInr)}
            footer="Sample"
            footerTone="muted"
          />
        </div>
        <div className="grid gap-[14px] lg:grid-cols-3">
          <Card title="Service readiness">
            <ul className="divide-y divide-line text-[12px]">
              {components.map(([name, value]) => (
                <li key={name} className="flex justify-between py-2">
                  <span className="text-ink-2">{name.replaceAll('_', ' ')}</span>
                  <span className="font-mono text-ink">
                    {typeof value === 'object' ? JSON.stringify(value).slice(0, 24) : String(value)}
                  </span>
                </li>
              ))}
            </ul>
          </Card>
          <Card title="Models">
            {isPending ? (
              <Skeleton className="h-24 w-full" />
            ) : (
              <ul className="flex flex-col gap-2 text-[12px]">
                {(platform?.models ?? []).map((model, i) => (
                  <li key={i} className="flex justify-between gap-3">
                    <span className="text-ink-2">{model.role ?? 'model'}</span>
                    <span className="truncate font-mono text-ink">{model.model ?? model.name}</span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
          <Card title="Kill switches">
            {isPending ? (
              <Skeleton className="h-24 w-full" />
            ) : (
              <ul className="flex flex-col gap-3">
                {Object.entries(platform?.flags ?? {}).map(([flag, value]) => (
                  <li key={flag} className="flex items-center justify-between gap-3 text-[12px]">
                    <span className="text-ink">{flag.replaceAll('_', ' ')}</span>
                    <Toggle
                      checked={flagEnabled(value)}
                      label={flag}
                      onChange={(enabled) => setFlag.mutate({ flag, enabled })}
                    />
                  </li>
                ))}
              </ul>
            )}
            {setFlag.isError && <p className="mt-3 text-[12px] text-danger">{errorMessage(setFlag.error)}</p>}
          </Card>
        </div>
        <Card title="Recent incidents" action={<SampleBadge />}>
          <ul className="divide-y divide-line">
            {SAMPLE.incidents.map((incident) => (
              <li key={incident.title} className="flex items-center justify-between gap-3 py-3 text-[12px]">
                <span className="text-ink">{incident.title}</span>
                <span className="flex items-center gap-3">
                  <span className="font-mono text-mute">{incident.at}</span>
                  <Badge tone={incident.status === 'Resolved' ? 'green' : 'yellow'}>{incident.status}</Badge>
                </span>
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </>
  )
}
