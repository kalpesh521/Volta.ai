import { useState } from 'react'
import { Link } from 'react-router'
import type { Automation } from '@/api/endpoints/automations'
import { errorMessage } from '@/api/errors'
import { Badge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { ConfirmDialog } from '@/components/app/ConfirmDialog'
import { PageHeader } from '@/components/app/PageHeader'
import { EmptyState, ErrorState, Skeleton } from '@/components/app/States'
import { Button } from '@/components/ui/Button'
import { Toggle } from '@/components/ui/Toggle'
import { GearIcon, PlusIcon, ShieldIcon, TrashIcon } from '@/components/ui/icons'
import { useAutomationMutations, useAutomations } from '@/features/automation/queries'
import { fireTiming, timingWords } from '@/features/automation/ruleStatus'
import { useAutomationSettings, useSetAutomationPaused } from '@/features/automation/settingsQueries'
import { formatDay, formatTime } from '@/lib/dates'
import { cn } from '@/lib/cn'

const STATUS_TONE = {
  active: 'green',
  paused: 'neutral',
  pending_approval: 'yellow',
  rejected: 'red',
} as const

const STATUS_LABEL = {
  active: 'active',
  paused: 'paused',
  pending_approval: 'waiting for approval',
  rejected: 'rejected',
} as const

const when = (date: Date | string) => `${formatDay(date)}, ${formatTime(date)}`

function KillSwitch() {
  const settings = useAutomationSettings()
  const setPaused = useSetAutomationPaused()
  const [confirming, setConfirming] = useState(false)
  const paused = settings.data?.paused ?? false
  const cancelled = setPaused.data?.paused ? setPaused.data.cancelled_confirmations : 0

  if (settings.isPending) return <Skeleton className="h-24 w-full" />
  if (settings.isError)
    return <ErrorState message={errorMessage(settings.error)} onRetry={() => void settings.refetch()} />

  return (
    <>
      {paused && (
        <div
          role="alert"
          className="flex items-center gap-3 rounded-[14px] border border-danger/50 bg-danger/10 px-4 py-3 text-[13px] text-ink"
        >
          <ShieldIcon size={18} className="shrink-0 text-danger-ink" />
          <span>
            Automation is paused for this home
            {settings.data?.paused_at ? ` since ${when(settings.data.paused_at)}` : ''}. Rules are not running and
            devices cannot be switched from Volta until you resume.
            {cancelled > 0 &&
              ` ${cancelled} waiting confirmation${cancelled === 1 ? ' was' : 's were'} cancelled.`}
          </span>
        </div>
      )}
      <Card>
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <p className="text-[15px] font-semibold text-ink">
              {paused ? 'Automation paused' : 'Automation is running'}
            </p>
            <p className="mt-1 text-[12px] text-mute">
              Rules watch your system and notify you with a ready action. Nothing switches until you confirm.
            </p>
          </div>
          <div className="flex items-center gap-3">
            <span className={cn('text-[12px] font-semibold', paused ? 'text-danger-ink' : 'text-success-ink')}>
              {paused ? 'PAUSED' : 'ON'}
            </span>
            <Toggle
              checked={!paused}
              onChange={(on) => (on ? setPaused.mutate(false) : setConfirming(true))}
              label="Automation for this home"
              size="lg"
              danger
            />
          </div>
        </div>
        {setPaused.isError && (
          <p role="alert" className="mt-3 text-[12px] text-danger-ink">
            {errorMessage(setPaused.error)}
          </p>
        )}
      </Card>
      <ConfirmDialog
        open={confirming}
        title="Pause all automation?"
        confirmLabel="Pause automation"
        danger
        pending={setPaused.isPending}
        onCancel={() => setConfirming(false)}
        onConfirm={() => {
          setConfirming(false)
          setPaused.mutate(true)
        }}
      >
        Every rule for this home stops, device actions cannot be proposed or confirmed, and any confirmation
        waiting for you is cancelled. Turn it back on any time.
      </ConfirmDialog>
    </>
  )
}

function RuleTiming({ rule }: { rule: Automation }) {
  const { lastFiredAt, cooldownUntil } = fireTiming(rule)
  return (
    <p className="mt-1 font-mono text-[10px] text-mute">
      {lastFiredAt ? `Last fired ${when(lastFiredAt)}` : 'Not fired yet'}
      {rule.fire_count > 0 && ` · ${rule.fire_count}× in total`}
      {rule.status === 'active' &&
        (cooldownUntil ? ` · can fire again after ${when(cooldownUntil)}` : ' · ready to fire')}
    </p>
  )
}

export default function AutomationPage() {
  const { data, isPending, isError, error, refetch } = useAutomations()
  const { transition, remove } = useAutomationMutations()
  const [deleting, setDeleting] = useState<Automation | null>(null)
  const settings = useAutomationSettings()
  const homePaused = settings.data?.paused ?? false
  const pausedCount = data?.filter((a) => a.status === 'paused').length ?? 0

  return (
    <>
      <PageHeader
        title="Automation"
        subtitle="Smart, but on your terms. Nothing runs without a rule you approved."
        actions={
          <Link
            to="/app/automation/new"
            className="inline-flex h-9 items-center gap-1.5 rounded-[9px] bg-sunrise px-3.5 text-[12px] font-semibold text-obsidian"
          >
            <PlusIcon size={14} /> New rule
          </Link>
        }
      />
      <div className="flex flex-col gap-[14px]">
        <KillSwitch />
        <Card
          title={data ? `${data.length} rules · ${pausedCount} paused` : 'Rules'}
          className={cn(homePaused && 'opacity-60')}
        >
          {isPending ? (
            <Skeleton className="h-32 w-full" />
          ) : isError ? (
            <ErrorState message={errorMessage(error)} onRetry={() => void refetch()} />
          ) : !data.length ? (
            <EmptyState
              icon={<GearIcon />}
              title="No rules yet"
              body="Describe one in plain words and Volta will build it for you to check."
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
                    <p className="flex flex-wrap items-center gap-2 text-[13px] font-semibold text-ink">
                      {rule.name}
                      <Badge tone={STATUS_TONE[rule.status]}>{STATUS_LABEL[rule.status]}</Badge>
                    </p>
                    <p className="mt-1 text-[12px] text-ink-2">{rule.summary}</p>
                    <p className="mt-1 text-[11px] text-mute">{timingWords(rule)}</p>
                    {rule.pause_reason && rule.status !== 'active' && (
                      <p className="mt-1 text-[11px] text-accent-ink">{rule.pause_reason}</p>
                    )}
                    <RuleTiming rule={rule} />
                  </div>
                  <div className="flex items-center gap-2">
                    {rule.status === 'active' || rule.status === 'paused' ? (
                      <Toggle
                        checked={rule.status === 'active'}
                        label={`${rule.name} enabled`}
                        onChange={(on) => transition.mutate({ id: rule.id, action: on ? 'resume' : 'pause' })}
                      />
                    ) : rule.status === 'pending_approval' ? (
                      <Link to={`/app/automation/new?review=${rule.id}`} className="text-[12px] text-accent-ink">
                        Review
                      </Link>
                    ) : null}
                    <Button
                      size="xs"
                      variant="ghost"
                      aria-label={`Delete ${rule.name}`}
                      onClick={() => {
                        remove.reset()
                        setDeleting(rule)
                      }}
                    >
                      <TrashIcon size={15} />
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          )}
          {transition.isError && <p className="mt-3 text-[12px] text-danger-ink">{errorMessage(transition.error)}</p>}
        </Card>
      </div>
      <ConfirmDialog
        open={deleting !== null}
        title="Delete rule"
        confirmLabel="Delete"
        danger
        pending={remove.isPending}
        error={remove.isError ? errorMessage(remove.error) : null}
        onCancel={() => setDeleting(null)}
        onConfirm={() => deleting && remove.mutate(deleting.id, { onSuccess: () => setDeleting(null) })}
      >
        Delete “<span className="text-ink">{deleting?.name}</span>”? It stops watching your system and is removed for
        good.
      </ConfirmDialog>
    </>
  )
}
