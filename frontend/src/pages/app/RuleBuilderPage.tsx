import { useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import type { Automation } from '@/api/endpoints/automations'
import { errorMessage } from '@/api/errors'
import { Badge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { Slider } from '@/components/app/Choice'
import { Field, Input, Select } from '@/components/app/Field'
import { PageHeader } from '@/components/app/PageHeader'
import { EmptyState, Spinner } from '@/components/app/States'
import { Bars } from '@/components/charts/Bars'
import { Button } from '@/components/ui/Button'
import { CheckIcon, LockIcon } from '@/components/ui/icons'
import { Toggle } from '@/components/ui/Toggle'
import { useAutomationMutations, useAutomations } from '@/features/automation/queries'
import {
  buildRule,
  DEFAULT_DRAFT,
  describeDraft,
  parseSentence,
  type RuleDraft,
} from '@/features/automation/ruleBuilder'
import { useEnergyProfile } from '@/features/energy/queries'
import { weekdayInitial } from '@/lib/dates'
import { cn } from '@/lib/cn'

const STEPS = ['Describe', 'Build rule', 'Safety check', 'Dry run', 'Approve'] as const
const EXAMPLE = 'When the battery is above 80% and it’s sunny, run the geyser for 30 minutes.'

function Block({ tag, tone, children }: { tag: string; tone: string; children: React.ReactNode }) {
  return (
    <div className={cn('rounded-[12px] border p-4', tone)}>
      <p className="mb-3 font-mono text-[10px] tracking-[0.08em] uppercase">{tag}</p>
      <div className="flex flex-col gap-3 text-[13px] text-ink">{children}</div>
    </div>
  )
}

export default function RuleBuilderPage() {
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const { data: profile } = useEnergyProfile()
  const { data: automations } = useAutomations()
  const { create, approve, remove } = useAutomationMutations()
  const devices = useMemo(
    () =>
      (profile?.devices ?? [])
        .filter((d) => d.controllable)
        .map((d) => ({ id: d.device_id, name: d.device_name, critical: d.critical })),
    [profile],
  )
  const reviewing = automations?.find((a) => a.id === params.get('review'))

  const [chosenStep, setStep] = useState(0)
  const step = reviewing && chosenStep < 3 ? 3 : chosenStep
  const [sentence, setSentence] = useState(EXAMPLE)
  const [draft, setDraft] = useState<RuleDraft>(DEFAULT_DRAFT)
  const [created, setCreated] = useState<Automation | null>(null)
  const proposal = created ?? reviewing ?? null
  const device = devices.find((d) => d.id === draft.device)
  const set = <K extends keyof RuleDraft>(key: K, value: RuleDraft[K]) =>
    setDraft((prev) => ({ ...prev, [key]: value }))

  const checks = [
    { label: 'Device exists in your home', ok: !!device },
    { label: 'Not a critical appliance', ok: !(device?.critical && draft.action === 'turn_off') },
    { label: 'Battery reserve respected', ok: draft.socAbove >= 20 },
    {
      label: 'No conflicting rules',
      ok: !automations?.some(
        (a) =>
          a.status === 'active' &&
          a.rule.actions.some((x) => 'device' in x && x.device === draft.device && x.action !== draft.action),
      ),
    },
  ]
  const safe = checks.every((c) => c.ok)
  const perDay = Object.entries(proposal?.dry_run.per_day ?? {})

  const runDry = async () => {
    const result = await create.mutateAsync(buildRule(draft))
    setCreated(result)
    setStep(3)
  }

  return (
    <>
      <PageHeader
        title="New automation rule"
        subtitle="Describe it in plain words. Volta builds it, checks it, tests it on last week and waits for your approval."
      />
      <ol className="mb-[14px] flex gap-2 overflow-x-auto scrollbar-none">
        {STEPS.map((label, i) => (
          <li key={label} className="shrink-0">
            <span
              className={cn(
                'inline-flex h-8 items-center gap-2 rounded-full border px-3 text-[11px]',
                i === step
                  ? 'border-volta/70 bg-volta/10 text-accent-ink'
                  : i < step
                    ? 'border-success/40 text-success'
                    : 'border-line text-mute',
              )}
            >
              {i < step ? <CheckIcon size={12} /> : i + 1} {label}
            </span>
          </li>
        ))}
      </ol>
      <div className="grid gap-[14px] lg:grid-cols-[1fr_310px]">
        <Card>
          {step === 0 && (
            <div className="flex flex-col gap-4">
              <Field label="Describe your rule">
                {(id) => (
                  <textarea
                    id={id}
                    value={sentence}
                    onChange={(e) => setSentence(e.target.value)}
                    rows={4}
                    className="w-full rounded-[10px] border border-line bg-field p-3.5 text-[14px] text-ink focus:border-volta/60 focus:outline-none"
                  />
                )}
              </Field>
              <div className="flex justify-end">
                <Button
                  size="sm"
                  onClick={() => {
                    setDraft(parseSentence(sentence, draft, devices))
                    setStep(1)
                  }}
                  disabled={sentence.trim().length < 8}
                >
                  Build rule →
                </Button>
              </div>
            </div>
          )}
          {step === 1 && (
            <div className="flex flex-col gap-4">
              <Field label="Rule name">
                {(id) => (
                  <Input
                    id={id}
                    value={draft.name}
                    maxLength={80}
                    onChange={(e) => set('name', e.target.value)}
                  />
                )}
              </Field>
              <div className="grid gap-[14px] md:grid-cols-2">
                <Block tag="When" tone="border-silver/40 bg-silver/5 text-silver">
                  <span>Battery above {draft.socAbove}%</span>
                  <Slider
                    label="Battery threshold"
                    value={draft.socAbove}
                    min={20}
                    max={100}
                    step={5}
                    onChange={(v) => set('socAbove', v)}
                    format={(v) => `${v}%`}
                  />
                </Block>
                <Block tag="If" tone="border-solar/40 bg-solar/5 text-accent-ink">
                  <label className="flex items-center justify-between gap-3">
                    Only when sunny (solar ≥ {draft.sunKw} kW)
                    <Toggle
                      checked={draft.requireSun}
                      onChange={(v) => set('requireSun', v)}
                      label="Require sun"
                    />
                  </label>
                </Block>
                <Block tag="Then" tone="border-volta/40 bg-volta/5 text-accent-ink">
                  <Select
                    aria-label="Device"
                    value={draft.device}
                    onChange={(e) => set('device', e.target.value)}
                  >
                    <option value="">Choose a device…</option>
                    {devices.map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.name}
                        {d.critical ? ' (critical)' : ''}
                      </option>
                    ))}
                  </Select>
                  <Select
                    aria-label="Action"
                    value={draft.action}
                    onChange={(e) => set('action', e.target.value as RuleDraft['action'])}
                  >
                    <option value="turn_on">Turn on</option>
                    <option value="turn_off">Turn off</option>
                  </Select>
                  {draft.action === 'turn_on' && (
                    <Slider
                      label="Duration"
                      value={draft.durationMinutes}
                      min={10}
                      max={180}
                      step={10}
                      onChange={(v) => set('durationMinutes', v)}
                      format={(v) => `${v} min`}
                    />
                  )}
                </Block>
                <Block tag="Limits" tone="border-steel/60 text-ink-2">
                  <Slider
                    label="Maximum runs per day"
                    value={draft.maxPerDay}
                    min={1}
                    max={6}
                    onChange={(v) => set('maxPerDay', v)}
                    format={(v) => `${v}× / day`}
                  />
                </Block>
              </div>
              {device && (
                <p className="rounded-[10px] bg-field/70 px-3.5 py-2.5 text-[12px] text-ink-2">
                  “{describeDraft(draft, device.name)}”
                </p>
              )}
              {!devices.length && (
                <EmptyState
                  title="No controllable devices found"
                  body="Add smart plugs during setup to automate appliances."
                />
              )}
              <div className="flex justify-between">
                <Button size="sm" variant="ghost" onClick={() => setStep(0)}>
                  ← Back
                </Button>
                <Button size="sm" onClick={() => setStep(2)} disabled={!device}>
                  Continue to safety checks →
                </Button>
              </div>
            </div>
          )}
          {step === 2 && (
            <div className="flex flex-col gap-4">
              <ul className="flex flex-col gap-2.5">
                {checks.map((check) => (
                  <li
                    key={check.label}
                    className={cn(
                      'flex items-center gap-3 rounded-[12px] border px-4 py-3 text-[13px]',
                      check.ok ? 'border-success/30 text-ink' : 'border-danger/40 text-danger',
                    )}
                  >
                    {check.ok ? <CheckIcon size={16} className="text-success" /> : <LockIcon size={16} />}
                    {check.label}
                  </li>
                ))}
              </ul>
              {create.isError && (
                <p role="alert" className="text-[12px] text-danger">
                  {errorMessage(create.error)}
                </p>
              )}
              <div className="flex justify-between">
                <Button size="sm" variant="ghost" onClick={() => setStep(1)}>
                  ← Back
                </Button>
                <Button
                  size="sm"
                  onClick={() => void runDry()}
                  disabled={!safe || create.isPending}
                  icon={create.isPending ? <Spinner /> : undefined}
                >
                  Run dry test
                </Button>
              </div>
            </div>
          )}
          {step >= 3 && proposal && (
            <div className="flex flex-col gap-4">
              <p className="text-[13px] text-ink-2">{proposal.summary}</p>
              <div className="rounded-[12px] border border-line p-4">
                <p className="text-[13px] text-ink">
                  Over the last {Math.round(proposal.dry_run.history_days ?? 7)} days this would have run{' '}
                  <strong className="text-accent-ink">{proposal.dry_run.fired_count ?? 0}×</strong>.
                </p>
                {perDay.length > 0 && (
                  <Bars
                    ariaLabel="Dry run fires per day"
                    height={90}
                    unit="runs"
                    data={perDay.map(([day, count]) => ({ label: weekdayInitial(day), value: count }))}
                  />
                )}
                {proposal.dry_run.noisy && (
                  <p className="mt-2 text-[12px] text-accent-ink">
                    This rule would fire often. Consider a higher threshold.
                  </p>
                )}
              </div>
              {approve.isError && (
                <p role="alert" className="text-[12px] text-danger">
                  {errorMessage(approve.error)}
                </p>
              )}
              <div className="flex flex-wrap justify-between gap-2">
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => {
                    remove.mutate(proposal.id)
                    navigate('/app/automation')
                  }}
                >
                  Discard
                </Button>
                <Button
                  size="sm"
                  disabled={approve.isPending}
                  icon={approve.isPending ? <Spinner /> : undefined}
                  onClick={() =>
                    approve.mutate(
                      { id: proposal.id, fingerprint: proposal.fingerprint },
                      { onSuccess: () => navigate('/app/automation') },
                    )
                  }
                >
                  Approve rule
                </Button>
              </div>
            </div>
          )}
        </Card>
        <div className="flex flex-col gap-[14px]">
          <Card title="Safety checks">
            <ul className="flex flex-col gap-2 text-[12px]">
              {checks.map((check) => (
                <li key={check.label} className="flex items-center gap-2 text-ink-2">
                  {check.ok ? (
                    <CheckIcon size={13} className="text-success" />
                  ) : (
                    <LockIcon size={13} className="text-danger" />
                  )}
                  {check.label}
                </li>
              ))}
            </ul>
          </Card>
          <Card title="How approval works">
            <p className="text-[12px] leading-relaxed text-ink-2">
              The rule is saved as <Badge tone="yellow">pending approval</Badge> and only runs after you
              approve exactly the version you tested. Pause or delete it any time from{' '}
              <Link to="/app/automation" className="text-accent-ink">
                Automation
              </Link>
              .
            </p>
          </Card>
        </div>
      </div>
    </>
  )
}
