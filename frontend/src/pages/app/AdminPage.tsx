import { useState } from 'react'
import type { PlatformState } from '@/api/endpoints/admin'
import { errorMessage } from '@/api/errors'
import { Badge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { ConfirmDialog } from '@/components/app/ConfirmDialog'
import { PageHeader } from '@/components/app/PageHeader'
import { ErrorState, Skeleton } from '@/components/app/States'
import { StatTile } from '@/components/app/StatTile'
import { Button } from '@/components/ui/Button'
import { Toggle } from '@/components/ui/Toggle'
import { type FlagChange, useFlagChange, usePlatform, usePlatformStats, useReadiness } from '@/features/admin/queries'
import { budgetEntries, flagLabel, formatValue, humanKey } from '@/features/admin/view'

function KeyValues({ entries }: { entries: [string, unknown][] }) {
  return (
    <dl className="divide-y divide-line text-[12px]">
      {entries.map(([key, value]) => (
        <div key={key} className="flex flex-col gap-0.5 py-2 sm:flex-row sm:justify-between sm:gap-4">
          <dt className="shrink-0 text-ink-2">{humanKey(key)}</dt>
          <dd className="min-w-0 font-mono break-words text-ink sm:text-right">{formatValue(value)}</dd>
        </div>
      ))}
    </dl>
  )
}

function StatsRow() {
  const { data, isPending, isError } = usePlatformStats()
  const footer = isError ? 'Couldn’t load' : 'Live from the database'
  const tone = isError ? 'red' : 'muted'
  const show = (value: number | undefined) => (value === undefined ? '—' : value.toLocaleString('en-IN'))
  return (
    <div className="grid grid-cols-2 gap-[14px] xl:grid-cols-4">
      <StatTile label="Users" value={show(data?.users)} loading={isPending} footer={footer} footerTone={tone} />
      <StatTile
        label="Homes set up"
        value={show(data?.homes_set_up)}
        loading={isPending}
        footer={data ? `of ${show(data.homes)} homes created` : footer}
        footerTone={tone}
      />
      <StatTile
        label="AI questions today"
        value={show(data?.ai_questions_today)}
        loading={isPending}
        footer={data ? 'Since midnight IST' : footer}
        footerTone={tone}
      />
      <StatTile
        label="People asking today"
        value={show(data?.ai_users_today)}
        loading={isPending}
        footer={data ? 'Distinct users since midnight IST' : footer}
        footerTone={tone}
      />
    </div>
  )
}

function describeChange(change: FlagChange, platform: PlatformState | undefined) {
  const label = flagLabel(change.flag)
  if ('reset' in change) {
    const baseline = platform && platform.flags[change.flag] !== undefined ? !platform.flags[change.flag] : null
    return {
      title: 'Reset to baseline?',
      action: 'Reset',
      body: `Remove the runtime override for “${label}”. It goes back to the environment setting${
        baseline === null ? '' : ` (${baseline ? 'on' : 'off'})`
      } on every API pod.`,
    }
  }
  return {
    title: change.enabled ? `Turn on ${label}?` : `Turn off ${label}?`,
    action: change.enabled ? 'Turn on' : 'Turn off',
    body: `This takes effect immediately on every API pod for every user, until it is changed or reset.`,
  }
}

function KillSwitches({ platform }: { platform: PlatformState }) {
  const change = useFlagChange()
  const [pending, setPending] = useState<FlagChange | null>(null)
  const busyFlag = change.isPending ? change.variables?.flag : null
  const copy = pending ? describeChange(pending, platform) : null

  return (
    <Card title="Kill switches">
      <ul className="flex flex-col gap-3">
        {Object.entries(platform.flags).map(([flag, enabled]) => {
          const overridden = platform.flag_sources?.[flag] === 'override'
          const busy = busyFlag === flag
          return (
            <li key={flag} className="flex items-center justify-between gap-3 text-[12px]">
              <div className="min-w-0">
                <p className="text-ink">{flagLabel(flag)}</p>
                <p className="flex flex-wrap items-center gap-2 text-[11px] text-mute">
                  <span className="font-mono">{flag}</span>
                  {overridden ? <Badge tone="yellow">Override</Badge> : <Badge>Environment</Badge>}
                </p>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                {overridden && (
                  <Button
                    size="xs"
                    variant="ghost"
                    disabled={change.isPending}
                    onClick={() => setPending({ flag, reset: true })}
                  >
                    Reset
                  </Button>
                )}
                <span className={busy || change.isPending ? 'pointer-events-none opacity-50' : undefined} aria-busy={busy}>
                  <Toggle
                    checked={enabled}
                    label={flagLabel(flag)}
                    onChange={change.isPending ? undefined : (next) => setPending({ flag, enabled: next })}
                  />
                </span>
              </div>
            </li>
          )
        })}
      </ul>
      {change.isError && !pending && (
        <p role="alert" className="mt-3 text-[12px] text-danger-ink">
          {errorMessage(change.error)}
        </p>
      )}
      <ConfirmDialog
        open={pending !== null}
        title={copy?.title ?? ''}
        confirmLabel={copy?.action ?? 'Confirm'}
        danger={pending !== null && !('reset' in pending) && !pending.enabled}
        pending={change.isPending}
        error={change.isError ? errorMessage(change.error) : null}
        onConfirm={() => pending && change.mutate(pending, { onSuccess: () => setPending(null) })}
        onCancel={() => {
          change.reset()
          setPending(null)
        }}
      >
        {copy?.body}
      </ConfirmDialog>
    </Card>
  )
}

export default function AdminPage() {
  const { data: platform, isPending, isError, error, refetch } = usePlatform()
  const { data: ready, isError: readyError } = useReadiness()
  const components = ready ? Object.entries(ready).filter(([key]) => key !== 'status') : []
  const platformBody = (render: (p: PlatformState) => React.ReactNode) =>
    isPending ? (
      <Skeleton className="h-24 w-full" />
    ) : isError || !platform ? (
      <ErrorState message={errorMessage(error, 'Couldn’t load platform settings.')} onRetry={() => void refetch()} />
    ) : (
      render(platform)
    )

  return (
    <>
      <PageHeader
        eyebrow="Volta operations"
        title="Platform monitoring"
        subtitle="Health, AI usage and kill switches."
        actions={
          <Badge tone={ready?.status === 'ok' ? 'green' : readyError ? 'red' : 'orange'} dot>
            {ready?.status ?? (readyError ? 'unreachable' : 'checking')}
          </Badge>
        }
      />
      <div className="flex flex-col gap-[14px]">
        <StatsRow />
        <div className="grid gap-[14px] lg:grid-cols-3">
          <Card title="Service readiness">
            {readyError ? (
              <p className="text-[12px] text-danger-ink">The readiness check didn’t answer.</p>
            ) : !ready ? (
              <Skeleton className="h-24 w-full" />
            ) : (
              <KeyValues entries={components} />
            )}
          </Card>
          <Card title="Models">
            {platformBody((p) => (
              <ul className="flex flex-col gap-2 text-[12px]">
                {p.models.map((model) => (
                  <li key={`${model.role}:${model.model}`} className="flex items-center justify-between gap-3">
                    <span className="text-ink-2">{humanKey(model.role)}</span>
                    <span className="flex min-w-0 items-center gap-2">
                      <span className="truncate font-mono text-ink" title={`${model.provider} · ${model.model}`}>
                        {model.provider} · {model.model}
                      </span>
                      <Badge tone={model.available ? 'green' : 'red'}>{model.available ? 'Up' : 'Down'}</Badge>
                    </span>
                  </li>
                ))}
              </ul>
            ))}
          </Card>
          {isPending ? (
            <Card title="Kill switches">
              <Skeleton className="h-24 w-full" />
            </Card>
          ) : platform ? (
            <KillSwitches platform={platform} />
          ) : (
            <Card title="Kill switches">{platformBody(() => null)}</Card>
          )}
        </div>
        <div className="grid gap-[14px] lg:grid-cols-2">
          <Card title="AI budget">{platformBody((p) => <KeyValues entries={budgetEntries(p.budget)} />)}</Card>
          <Card title="Guardrails">{platformBody((p) => <KeyValues entries={Object.entries(p.guard)} />)}</Card>
          <Card title="Model routing">
            {platformBody((p) => <KeyValues entries={Object.entries(p.routing ?? {})} />)}
          </Card>
          <Card title="Prompt versions">
            {platformBody((p) => (
              <KeyValues
                entries={Object.entries(p.prompts).map(([name, row]) => [
                  name,
                  `${row.active} (${row.registered.length} registered)`,
                ])}
              />
            ))}
          </Card>
        </div>
      </div>
    </>
  )
}
