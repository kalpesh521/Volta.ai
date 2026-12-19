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
import { DURATION_RANGE, MAX_PER_DAY_RANGE, parseSentence } from '@/features/automation/parseSentence'
import { useAutomationMutations, useAutomations } from '@/features/automation/queries'
import {
  availableTriggers,
  buildRule,
  DEFAULT_DRAFT,
  describeDraft,
  draftName,
  hasBattery,
  surplusKw,
  usesBatteryLevel,
  systemKind,
  type BuilderDevice,
  type HomeSystem,
  type RuleDraft,
  type TriggerKind,
} from '@/features/automation/ruleBuilder'
import { historySpan, SERVER_CHECKS, serverProblems } from '@/features/automation/ruleStatus'
import type { LiveEnergy } from '@/api/endpoints/energy'
import { useEnergyProfile, useHomeTimeZone, useLiveEnergy } from '@/features/energy/queries'
import { NOT_REPORTED } from '@/features/energy/reported'
import { weekdayInitial } from '@/lib/dates'
import { cn } from '@/lib/cn'

const STEPS = ['Describe', 'Build rule', 'Safety check', 'Dry run', 'Approve'] as const
const EXAMPLE = 'When there is spare solar between 10 and 2, run the geyser for 30 minutes.'
const TRIGGER_LABEL: Record<TriggerKind, string> = {
  surplus: 'Spare solar covers the device',
  battery_above: 'Battery at or above',
  battery_below: 'Battery at or below',
}

function Block({ tag, tone, children }: { tag: string; tone: string; children: React.ReactNode }) {
  return (
    <div className={cn('rounded-[12px] border p-4', tone)}>
      <p className="mb-3 font-mono text-[10px] tracking-[0.08em] uppercase">{tag}</p>
      <div className="flex flex-col gap-3 text-[13px] text-ink">{children}</div>
    </div>
  )
}

function ChecksList({ proposal, problems }: { proposal: Automation | null; problems: string[] }) {
  if (problems.length)
    return (
      <ul className="flex flex-col gap-2 text-[12px]">
        {problems.map((problem) => (
          <li key={problem} className="flex items-start gap-2 text-danger-ink">
            <LockIcon size={13} className="mt-0.5 shrink-0" />
            {problem}
          </li>
        ))}
      </ul>
    )
  if (!proposal)
    return (
      <p className="text-[12px] leading-relaxed text-ink-2">
        Not checked yet. Volta’s server checks the rule against your home when you run the safety check.
      </p>
    )
  return (
    <ul className="flex flex-col gap-2 text-[12px]">
      {SERVER_CHECKS.map((check) => (
        <li key={check} className="flex items-start gap-2 text-ink-2">
          <CheckIcon size={13} className="mt-0.5 shrink-0 text-success-ink" />
          {check}
        </li>
      ))}
    </ul>
  )
}

/** False only once a reading shows the inverter does not report the battery level (null, never 0). */
const selectSocReported = (live: LiveEnergy) => live.battery.soc_percent !== null

export default function RuleBuilderPage() {
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const { data: profile } = useEnergyProfile()
  const { data: socReported = true } = useLiveEnergy(selectSocReported)
  const timeZone = useHomeTimeZone()
  const { data: automations } = useAutomations()
  const { create, approve, remove } = useAutomationMutations()
  const devices = useMemo<BuilderDevice[]>(
    () =>
      (profile?.devices ?? [])
        .filter((d) => d.controllable)
        .map((d) => ({
          id: d.device_id,
          name: d.device_name,
          type: d.device_type,
          ratedKw: d.rated_power_kw,
          critical: d.critical,
        })),
    [profile],
  )
  const system = useMemo<HomeSystem>(
    () => ({
      kind: systemKind(profile?.system_type, profile?.battery_present ?? false),
      batteryReserve: profile?.battery_minimum_soc_percent ?? 20,
      socReported,
    }),
    [profile, socReported],
  )
  const reviewing = automations?.find((a) => a.id === params.get('review')) ?? null

  const [chosenStep, setStep] = useState(0)
  const step = reviewing && chosenStep < 3 ? 3 : chosenStep
  const [sentence, setSentence] = useState(EXAMPLE)
  const [draft, setDraft] = useState<RuleDraft>(DEFAULT_DRAFT)
  const [understood, setUnderstood] = useState<(keyof RuleDraft)[]>([])
  const [created, setCreated] = useState<Automation | null>(null)
  const proposal = created ?? reviewing
  const device = devices.find((d) => d.id === draft.device)
  // Battery-level triggers and the floor need a battery whose level the inverter reports.
  const battery = usesBatteryLevel(system)
  const levelMissing = hasBattery(system.kind) && !socReported
  const problems = serverProblems(create.error)
  const set = <K extends keyof RuleDraft>(key: K, value: RuleDraft[K]) =>
    setDraft((prev) => ({ ...prev, [key]: value }))
  const perDay = Object.entries(proposal?.dry_run.per_day ?? {})

  const build = () => {
    const base = { ...draft, socFloor: Math.max(draft.socFloor, system.batteryReserve) }
    const result = parseSentence(sentence, base, devices, { batteryTriggers: battery })
    setDraft(result.draft)
    setUnderstood(result.understood)
    setStep(1)
  }

  const runChecks = async () => {
    try {
      const result = await create.mutateAsync(buildRule(draft, system, device, undefined, timeZone))
      setCreated(result)
      setStep(3)
    } catch {
      // the error (validator problems or otherwise) is shown from `create.error`
    }
  }

  /** Delete the test rule before leaving, so it does not wait for approval. Stays on the page if the delete fails. */
  const discard = async (then: () => void) => {
    if (!proposal) return then()
    try {
      await remove.mutateAsync(proposal.id)
      setCreated(null)
      then()
    } catch {
      // shown from `remove.error`
    }
  }

  return (
    <>
      <PageHeader
        title="New automation rule"
        subtitle="Describe it in plain words. Volta builds it, checks it, tests it on recent readings and waits for your approval."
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
                    ? 'border-success/40 text-success-ink'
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
              <p className="text-[12px] text-mute">
                Mention a device, when it should run (spare solar, battery level, a time window) and for how long.
                You can check and change everything on the next step.
              </p>
              <div className="flex justify-end">
                <Button size="sm" onClick={build} disabled={sentence.trim().length < 8}>
                  Build rule →
                </Button>
              </div>
            </div>
          )}
          {step === 1 && (
            <div className="flex flex-col gap-4">
              {understood.length === 0 && (
                <p className="rounded-[10px] bg-field/70 px-3.5 py-2.5 text-[12px] text-ink-2">
                  Volta could not read details from your sentence. Set the rule up below.
                </p>
              )}
              <Field label="Rule name">
                {(id) => (
                  <Input
                    id={id}
                    value={draftName(draft, device?.name)}
                    maxLength={80}
                    onChange={(e) => setDraft((prev) => ({ ...prev, name: e.target.value, nameEdited: true }))}
                  />
                )}
              </Field>
              <div className="grid gap-[14px] md:grid-cols-2">
                <Block tag="When" tone="border-silver/40 bg-silver/5 text-silver light:border-line-strong light:text-ink-2">
                  <Select
                    aria-label="Trigger"
                    value={battery ? draft.trigger : 'surplus'}
                    onChange={(e) => set('trigger', e.target.value as TriggerKind)}
                  >
                    {availableTriggers(system.kind, socReported).map((kind) => (
                      <option key={kind} value={kind}>
                        {TRIGGER_LABEL[kind]}
                      </option>
                    ))}
                  </Select>
                  {draft.trigger !== 'surplus' && battery ? (
                    <Slider
                      label="Battery threshold"
                      value={draft.socThreshold}
                      min={10}
                      max={100}
                      step={5}
                      onChange={(v) => set('socThreshold', v)}
                      format={(v) => `${v}%`}
                    />
                  ) : (
                    <>
                      <span className="text-[12px] text-ink-2">
                        {system.kind === 'on_grid'
                          ? `Exporting at least ${surplusKw(device)} kW to the grid`
                          : system.kind === 'hybrid'
                            ? `Export plus battery charging of at least ${surplusKw(device)} kW`
                            : `Solar exceeding home use by at least ${surplusKw(device)} kW`}
                        {device ? ` (the ${device.name.toLowerCase()}’s rated power)` : ' (pick a device)'}
                      </span>
                      {levelMissing && (
                        <span className="text-[11px] text-mute">
                          Battery level: {NOT_REPORTED.toLowerCase()}, so rules can’t use it for this home.
                        </span>
                      )}
                      {battery && (
                        <Slider
                          label="Keep battery at or above"
                          value={draft.socFloor}
                          min={Math.min(system.batteryReserve, 100)}
                          max={100}
                          step={5}
                          onChange={(v) => set('socFloor', v)}
                          format={(v) => `${v}%`}
                        />
                      )}
                    </>
                  )}
                  <Slider
                    label="Must hold for"
                    value={draft.forMinutes}
                    min={0}
                    max={30}
                    onChange={(v) => set('forMinutes', v)}
                    format={(v) => (v ? `${v} min` : 'at once')}
                  />
                </Block>
                <Block tag="If" tone="border-solar/40 bg-solar/5 text-accent-ink">
                  <label className="flex items-center justify-between gap-3">
                    Only during a time window
                    <Toggle
                      checked={draft.window !== null}
                      onChange={(on) => set('window', on ? { start: '10:00', end: '15:00' } : null)}
                      label="Only during a time window"
                    />
                  </label>
                  {draft.window && (
                    <div className="grid grid-cols-2 gap-2">
                      <Input
                        type="time"
                        aria-label="From"
                        value={draft.window.start}
                        onChange={(e) => e.target.value && set('window', { ...draft.window!, start: e.target.value })}
                      />
                      <Input
                        type="time"
                        aria-label="Until"
                        value={draft.window.end}
                        onChange={(e) => e.target.value && set('window', { ...draft.window!, end: e.target.value })}
                      />
                    </div>
                  )}
                </Block>
                <Block tag="Then" tone="border-volta/40 bg-volta/5 text-accent-ink">
                  <Select aria-label="Device" value={draft.device} onChange={(e) => set('device', e.target.value)}>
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
                    <option value="turn_on">Suggest turning it on</option>
                    <option value="turn_off">Suggest turning it off</option>
                  </Select>
                  {draft.action === 'turn_on' && (
                    <Slider
                      label="Duration"
                      value={draft.durationMinutes}
                      min={DURATION_RANGE.min}
                      max={DURATION_RANGE.max}
                      step={5}
                      onChange={(v) => set('durationMinutes', v)}
                      format={(v) => `${v} min`}
                    />
                  )}
                </Block>
                <Block tag="Limits" tone="border-steel/60 text-ink-2">
                  <Slider
                    label="Maximum per day"
                    value={draft.maxPerDay}
                    min={MAX_PER_DAY_RANGE.min}
                    max={MAX_PER_DAY_RANGE.max}
                    onChange={(v) => set('maxPerDay', v)}
                    format={(v) => `${v}× / day`}
                  />
                  <Slider
                    label="Wait before suggesting again"
                    value={draft.cooldownMinutes}
                    min={10}
                    max={240}
                    step={10}
                    onChange={(v) => set('cooldownMinutes', v)}
                    format={(v) => `${v} min`}
                  />
                </Block>
              </div>
              {device && (
                <p className="rounded-[10px] bg-field/70 px-3.5 py-2.5 text-[12px] text-ink-2">
                  “{describeDraft(draft, system, device)}”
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
                  Continue to safety check →
                </Button>
              </div>
            </div>
          )}
          {step === 2 && (
            <div className="flex flex-col gap-4">
              <p className="text-[13px] text-ink-2">
                Volta’s server checks the rule against your home (devices, readings your system reports, limits) and
                replays it over your recent readings. It is saved as waiting for your approval and does nothing until
                you approve it.
              </p>
              {problems.length > 0 && (
                <div role="alert" className="rounded-[12px] border border-danger/40 p-4">
                  <p className="mb-2 text-[13px] font-semibold text-danger-ink">The rule needs changes</p>
                  <ChecksList proposal={null} problems={problems} />
                </div>
              )}
              {create.isError && !problems.length && (
                <p role="alert" className="text-[12px] text-danger-ink">
                  {errorMessage(create.error)}
                </p>
              )}
              <div className="flex justify-between">
                <Button size="sm" variant="ghost" onClick={() => setStep(1)}>
                  ← Edit rule
                </Button>
                <Button
                  size="sm"
                  onClick={() => void runChecks()}
                  disabled={create.isPending}
                  icon={create.isPending ? <Spinner /> : undefined}
                >
                  Run safety check and dry test
                </Button>
              </div>
            </div>
          )}
          {step >= 3 && proposal && (
            <div className="flex flex-col gap-4">
              <p className="text-[13px] text-ink-2">{proposal.summary}</p>
              <div className="rounded-[12px] border border-line p-4">
                {(proposal.dry_run.readings_used ?? 0) > 0 ? (
                  <p className="text-[13px] text-ink">
                    Over the last {historySpan(proposal.dry_run.history_days)} of readings this would have fired <strong className="text-accent-ink">{proposal.dry_run.fired_count ?? 0}×</strong>.
                  </p>
                ) : (
                  <p className="text-[13px] text-ink-2">
                    There are no recent readings to test it on yet, so the dry run could not show how often it fires.
                  </p>
                )}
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
                    This rule would fire often. Consider a longer hold time or wait.
                  </p>
                )}
              </div>
              {(approve.isError || remove.isError) && (
                <p role="alert" className="text-[12px] text-danger-ink">
                  {errorMessage(approve.error ?? remove.error)}
                </p>
              )}
              <div className="flex flex-wrap justify-between gap-2">
                <div className="flex gap-2">
                  <Button
                    size="sm"
                    variant="ghost"
                    disabled={remove.isPending}
                    onClick={() => void discard(() => navigate('/app/automation'))}
                  >
                    Discard
                  </Button>
                  {created && (
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={remove.isPending}
                      onClick={() => void discard(() => setStep(1))}
                    >
                      Edit rule
                    </Button>
                  )}
                </div>
                <Button
                  size="sm"
                  disabled={approve.isPending || remove.isPending}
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
            <ChecksList proposal={proposal} problems={proposal ? [] : problems} />
          </Card>
          <Card title="How approval works">
            <p className="text-[12px] leading-relaxed text-ink-2">
              The rule is saved as <Badge tone="yellow">waiting for approval</Badge> and only runs after you approve
              exactly the version you tested. When it fires it notifies you with a ready action; nothing switches
              until you confirm. Unapproved rules expire after 24 hours. Pause or delete rules any time from{' '}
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
