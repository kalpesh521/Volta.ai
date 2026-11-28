import { useState } from 'react'
import { Link } from 'react-router'
import { errorMessage } from '@/api/errors'
import { useAppDispatch, useAppSelector } from '@/app/hooks'
import { Badge, SampleBadge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { PageHeader } from '@/components/app/PageHeader'
import { EmptyState, ErrorState, Skeleton } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { Toggle } from '@/components/ui/Toggle'
import { GearIcon, PlusIcon, ShieldIcon, TrashIcon } from '@/components/ui/icons'
import { useAutomationMutations, useAutomations } from '@/features/automation/queries'
import { killSwitchChanged, selectKillSwitchStopped } from '@/features/ui/uiSlice'
import { formatDay } from '@/lib/dates'
import { cn } from '@/lib/cn'
import { SAMPLE } from '@/mocks'

const STATUS_TONE = {
  active: 'green',
  paused: 'neutral',
  pending_approval: 'yellow',
  rejected: 'red',
} as const

export default function AutomationPage() {
  const dispatch = useAppDispatch()
  const stopped = useAppSelector(selectKillSwitchStopped)
  const [mode, setMode] = useState<string>('assisted')
  const { data, isPending, isError, error, refetch } = useAutomations()
  const { transition, remove } = useAutomationMutations()
  const paused = data?.filter((a) => a.status === 'paused').length ?? 0

  return (
    <>
      <PageHeader
        title="Automation"
        subtitle="Smart, but on your terms. Nothing runs without a rule you approved."
        actions={
          <>
            <Badge tone="green" dot>
              Safety layer active
            </Badge>
            <Link
              to="/app/automation/new"
              className="inline-flex h-9 items-center gap-1.5 rounded-[9px] bg-sunrise px-3.5 text-[12px] font-semibold text-obsidian"
            >
              <PlusIcon size={14} /> New rule
            </Link>
          </>
        }
      />
      {stopped && (
        <div
          role="alert"
          className="mb-[14px] flex items-center gap-3 rounded-[14px] border border-danger/50 bg-danger/10 px-4 py-3 text-[13px] text-ink"
        >
          <ShieldIcon size={18} className="text-danger" />
          All automation stopped. Turn the kill switch off to resume.
        </div>
      )}
      <div className="flex flex-col gap-[14px]">
        <Card>
          <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <p className="text-[15px] font-semibold text-ink">
                {stopped ? 'All automation stopped' : 'Automation is active'}
              </p>
              <p className="mt-1 text-[12px] text-mute">
                Deterministic safety checks apply before any device command. Critical appliances are never
                switched off.
              </p>
            </div>
            <div className="flex items-center gap-3">
              <span className={cn('text-[12px] font-semibold', stopped ? 'text-danger' : 'text-success')}>
                {stopped ? 'STOPPED' : 'ON'}
              </span>
              <Toggle
                checked={!stopped}
                onChange={(on) => dispatch(killSwitchChanged(!on))}
                label="Automation kill switch"
                size="lg"
                danger
              />
            </div>
          </div>
        </Card>
        <div className="flex items-center justify-between">
          <h2 className="text-[13px] font-semibold text-ink">Automation mode</h2>
          <SampleBadge />
        </div>
        <section
          aria-label="Automation mode"
          className={cn(
            'grid grid-cols-1 gap-[14px] sm:grid-cols-2 xl:grid-cols-4',
            stopped && 'pointer-events-none opacity-50',
          )}
        >
          {SAMPLE.automationModes.map((item) => (
            <button
              key={item.key}
              type="button"
              aria-pressed={mode === item.key}
              onClick={() => setMode(item.key)}
              className={cn(
                'app-card flex min-h-[110px] flex-col items-start p-4 text-left transition-colors',
                mode === item.key && 'border-volta/60 bg-volta/[0.06]',
              )}
            >
              <span className="flex w-full items-center justify-between">
                <span className="text-[14px] font-semibold text-ink">{item.title}</span>
                {mode === item.key && <Badge tone="orange">Current</Badge>}
              </span>
              <span className="mt-2 text-[12px] text-mute">{item.body}</span>
            </button>
          ))}
        </section>
        <Card
          title={data ? `${data.length} rules · ${paused} paused` : 'Rules'}

          className={cn(stopped && 'opacity-50')}
        >
          {isPending ? (
            <Skeleton className="h-32 w-full" />
          ) : isError ? (
            <ErrorState message={errorMessage(error)} onRetry={() => void refetch()} />
          ) : !data.length ? (
            <EmptyState
              icon={<GearIcon />}
              title="No rules yet"
              body="Describe one in plain words and Suryaa will build it."
              action={
                <Link to="/app/automation/new" className="text-[12px] text-accent-ink">
                  Create your first rule →
                </Link>
              }
            />
          ) : (
            <ul className="divide-y divide-line">
              {data.map((rule) => (
                <li key={rule.id} className="flex flex-col gap-3 py-3.5 sm:flex-row sm:items-center">
                  <div className="min-w-0 flex-1">
                    <p className="flex items-center gap-2 text-[13px] font-semibold text-ink">
                      {rule.name}
                      <Badge tone={STATUS_TONE[rule.status]}>{rule.status.replace('_', ' ')}</Badge>
                    </p>
                    <p className="mt-1 text-[12px] text-ink-2">{rule.summary}</p>
                    <p className="mt-1 font-mono text-[10px] text-mute">
                      {rule.last_fired_at ? `Last run ${formatDay(rule.last_fired_at)}` : 'Not run yet'} ·
                      fired {rule.fire_count}×
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    {rule.status === 'active' || rule.status === 'paused' ? (
                      <Toggle
                        checked={rule.status === 'active'}
                        label={`${rule.name} enabled`}
                        onChange={(on) => transition.mutate({ id: rule.id, action: on ? 'resume' : 'pause' })}
                      />
                    ) : rule.status === 'pending_approval' ? (
                      <Link
                        to={`/app/automation/new?review=${rule.id}`}
                        className="text-[12px] text-accent-ink"
                      >
                        Review
                      </Link>
                    ) : null}
                    <Button
                      size="xs"
                      variant="ghost"
                      aria-label={`Delete ${rule.name}`}
                      onClick={() => remove.mutate(rule.id)}
                      disabled={remove.isPending}
                    >
                      <TrashIcon size={15} />
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          )}
          {(transition.isError || remove.isError) && (
            <p className="mt-3 text-[12px] text-danger">{errorMessage(transition.error ?? remove.error)}</p>
          )}
        </Card>
      </div>
    </>
  )
}
