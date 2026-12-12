import { useId, useState, type ComponentType } from 'react'
import {
  AlertIcon,
  BatteryIcon,
  CheckIcon,
  DownloadIcon,
  EyeIcon,
  FileIcon,
  FridgeIcon,
  LockIcon,
  PlusIcon,
  PowerIcon,
  RefreshIcon,
  ShieldCheckIcon,
  TrashIcon,
  UsersIcon,
  WaterIcon,
} from '@/components/ui/icons'
import { Toggle } from '@/components/ui/Toggle'
import {
  CONSENT_DEFAULTS,
  safetyContent,
  type ConsentKey,
  type DataRightKey,
  type FreshnessTone,
  type KillSwitchDeviceKey,
  type OutageFeatureKey,
  type SafetyLayerKey,
} from '@/content/marketing/safety'
import { Reveal } from '@/features/landing/sections/Reveal'
import { Section, SectionHeading } from '@/features/landing/sections/SectionHeading'
import { cn } from '@/lib/cn'
import { MarketingLayout } from '../MarketingLayout'
import { PageHero } from '../PageHero'

type IconComponent = ComponentType<{ size?: number; className?: string }>

/* ------------------------------------------------------------------ shared bits */

const CARD = 'rounded-[20px] border border-line bg-surface'

/** Chrome icon badge used for the safety layers. */
function ChromeBadge({ icon: Icon, size = 'md' }: { icon: IconComponent; size?: 'sm' | 'md' }) {
  return (
    <span
      aria-hidden
      className={cn(
        'grid shrink-0 place-items-center rounded-full bg-[linear-gradient(145deg,#FFFFFF,#C7CBD1_55%,#8A9099)] text-obsidian shadow-[inset_0_1px_0_#fff,0_6px_18px_rgba(0,0,0,0.25)]',
        size === 'md' ? 'size-12' : 'size-10',
      )}
    >
      <Icon size={size === 'md' ? 20 : 17} />
    </span>
  )
}

/** Small mono tag marking mock-ups that contain sample data. */
function IllustrativeTag({ children }: { children: string }) {
  return (
    <span className="rounded-full border border-line px-2.5 py-1 font-mono text-[10.5px] tracking-[0.04em] text-mute uppercase">
      {children}
    </span>
  )
}

/* ------------------------------------------------------------------ hero aside */

const DEVICE_ICONS: Record<KillSwitchDeviceKey, IconComponent> = {
  fridge: FridgeIcon,
  geyser: WaterIcon,
  battery: BatteryIcon,
}

/** Local-state kill switch preview. It has no effect outside this card. */
function KillSwitchDemo() {
  const t = safetyContent
  const [running, setRunning] = useState(true)

  return (
    <div className="glass relative mx-auto w-full max-w-[460px] rounded-[24px] p-5 sm:p-6">
      <div className="flex items-center justify-between gap-3">
        <p className="eyebrow">{t.killSwitch.title}</p>
        <IllustrativeTag>{t.killSwitch.tag}</IllustrativeTag>
      </div>

      <div
        className={cn(
          'mt-5 flex items-center justify-between gap-4 rounded-[18px] border p-4 transition-colors duration-300',
          running ? 'border-line bg-surface' : 'border-danger/50 bg-danger/10',
        )}
      >
        <div className="min-w-0">
          <p
            aria-live="polite"
            className={cn(
              'font-mono text-[15px] font-medium tracking-[0.02em] sm:text-[17px]',
              running ? 'text-ink' : 'text-danger-ink',
            )}
          >
            {running ? t.killSwitch.on : t.killSwitch.stopped}
          </p>
          <p className="mt-1 text-[13px] text-ink-2">
            {running ? t.killSwitch.onNote : t.killSwitch.stoppedBanner}
          </p>
        </div>
        <Toggle size="lg" danger checked={running} onChange={setRunning} label={t.killSwitch.switchLabel} />
      </div>

      <ul className="mt-4 space-y-2">
        {t.killSwitch.devices.map((device) => {
          const Icon = DEVICE_ICONS[device.key]
          const paused = !running && !device.critical
          return (
            <li
              key={device.key}
              className="flex items-center gap-3 rounded-[14px] border border-line bg-surface/70 px-3.5 py-3"
            >
              <span className="grid size-9 shrink-0 place-items-center rounded-full bg-surface-2 text-ink">
                <Icon size={17} />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-[14px] font-medium text-ink">{device.name}</span>
                <span className="block text-[12.5px] leading-snug text-mute">
                  {paused ? t.killSwitch.pausedStatus : device.status}
                </span>
              </span>
              {device.critical && <LockIcon size={16} className="shrink-0 text-accent-ink" />}
            </li>
          )
        })}
      </ul>

      <p className="mt-4 flex items-start gap-2 text-[12.5px] leading-snug text-mute">
        <ShieldCheckIcon size={15} className="mt-px shrink-0 text-success-ink" />
        {t.killSwitch.badge}
      </p>
    </div>
  )
}

/* ------------------------------------------------------------------ modes */

function ModesSection() {
  const t = safetyContent
  return (
    <Section id="modes">
      <SectionHeading eyebrow={t.modes.eyebrow} title={t.modes.title} body={t.modes.body} />
      <ol className="mt-14 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {t.modes.items.map((mode, i) => (
          <li key={mode.key} className="h-full">
            <Reveal delay={i * 0.06} className="h-full">
              <div className={cn(CARD, 'flex h-full flex-col p-6')}>
                <div className="flex items-center gap-3" aria-hidden>
                  <span className="font-mono text-[12px] text-mute">{String(i + 1).padStart(2, '0')}</span>
                  <span className="flex flex-1 gap-1">
                    {t.modes.items.map((m, j) => (
                      <span
                        key={m.key}
                        className={cn('h-1 flex-1 rounded-full', j <= i ? 'bg-sunrise' : 'bg-surface-2')}
                      />
                    ))}
                  </span>
                </div>
                <h3 className="mt-6 text-[17px] font-medium text-ink">{mode.name}</h3>
                <p className="mt-2 text-[14px] leading-relaxed text-ink-2">{mode.body}</p>
              </div>
            </Reveal>
          </li>
        ))}
      </ol>
    </Section>
  )
}

/* ------------------------------------------------------------------ safety layers */

const LAYER_ICONS: Record<SafetyLayerKey, IconComponent> = {
  checks: ShieldCheckIcon,
  critical: LockIcon,
  reserve: BatteryIcon,
  confirm: CheckIcon,
  rules: RefreshIcon,
  kill: PowerIcon,
}

function ConfirmationCardMock() {
  const t = safetyContent
  return (
    <div aria-hidden className="rounded-[20px] border border-volta/60 bg-surface p-5 sm:p-6">
      <div className="flex items-center justify-between gap-3">
        <p className="text-[13px] text-ink-2 italic">{t.confirmationCard.request}</p>
        <IllustrativeTag>{t.confirmationCard.tag}</IllustrativeTag>
      </div>
      <div className="mt-4 flex items-center justify-between gap-3">
        <p className="text-[16px] font-medium text-ink">{t.confirmationCard.title}</p>
        <span className="flex items-center gap-2 font-mono text-[12px] text-accent-ink">
          <svg viewBox="0 0 20 20" className="size-5 -rotate-90">
            <circle cx="10" cy="10" r="8" fill="none" strokeWidth="2" className="stroke-surface-2" />
            <circle
              cx="10"
              cy="10"
              r="8"
              fill="none"
              strokeWidth="2"
              strokeLinecap="round"
              strokeDasharray="50.27"
              strokeDashoffset="16"
              className="stroke-volta"
            />
          </svg>
          {t.confirmationCard.expiry}
        </span>
      </div>
      <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-3 border-y border-line py-4">
        {t.confirmationCard.fields.map((field) => (
          <div key={field.label} className="min-w-0">
            <dt className="text-[11.5px] tracking-[0.04em] text-mute uppercase">{field.label}</dt>
            <dd className="mt-0.5 text-[14px] text-ink">{field.text}</dd>
          </div>
        ))}
      </dl>
      <ul className="mt-4 space-y-2">
        {t.confirmationCard.checklist.map((item) => (
          <li key={item} className="flex items-center gap-2 text-[13px] text-ink-2">
            <CheckIcon size={14} className="shrink-0 text-success-ink" />
            {item}
          </li>
        ))}
      </ul>
      <div className="mt-5 flex flex-wrap gap-2">
        <span className="inline-flex h-10 items-center rounded-[12px] bg-sunrise px-4 text-[13px] font-semibold text-obsidian">
          {t.confirmationCard.confirm}
        </span>
        <span className="inline-flex h-10 items-center rounded-[12px] border border-line-strong px-4 text-[13px] text-ink">
          {t.confirmationCard.cancel}
        </span>
      </div>
    </div>
  )
}

function SafetyLayersSection() {
  const t = safetyContent
  return (
    <div className="bg-page">
      <Section id="layers">
        <SectionHeading eyebrow={t.layers.eyebrow} title={t.layers.title} body={t.layers.body} />

        <ul className="mt-14 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {t.layers.items.map((layer, i) => (
            <li key={layer.key} className="h-full">
              <Reveal delay={(i % 3) * 0.06} className="h-full">
                <div className={cn(CARD, 'h-full p-6')}>
                  <ChromeBadge icon={LAYER_ICONS[layer.key]} />
                  <h3 className="mt-6 text-[17px] font-medium text-ink">{layer.title}</h3>
                  <p className="mt-2 text-[14px] leading-relaxed text-ink-2">{layer.body}</p>
                </div>
              </Reveal>
            </li>
          ))}
        </ul>

        <div className="mt-16 grid gap-10 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)] lg:gap-16">
          <div>
            <h3 className="font-display text-[24px] leading-tight font-semibold tracking-[-0.02em] text-ink sm:text-[28px]">
              {t.rules.title}
            </h3>
            <ol className="mt-8 space-y-0">
              {t.rules.steps.map((step, i) => (
                <li key={step.key} className="relative flex gap-4 pb-7 last:pb-0">
                  {i < t.rules.steps.length - 1 && (
                    <span aria-hidden className="absolute top-9 bottom-0 left-[17px] w-px bg-line-strong" />
                  )}
                  <span
                    aria-hidden
                    className={cn(
                      'relative grid size-9 shrink-0 place-items-center rounded-full border font-mono text-[12px]',
                      i === t.rules.steps.length - 1
                        ? 'border-transparent bg-sunrise text-obsidian'
                        : 'border-line-strong bg-surface text-ink',
                    )}
                  >
                    {i + 1}
                  </span>
                  <div className="pt-1.5">
                    <p className="text-[16px] font-medium text-ink">{step.name}</p>
                    <p className="mt-1 text-[14px] leading-relaxed text-ink-2">{step.body}</p>
                  </div>
                </li>
              ))}
            </ol>
          </div>

          <div className="space-y-4">
            <ConfirmationCardMock />
            <div className={cn(CARD, 'p-5 sm:p-6')}>
              <p className="text-[13px] font-medium text-ink">{t.messages.title}</p>
              <ul className="mt-4 space-y-3">
                {t.messages.items.map((message) => (
                  <li key={message} className="flex items-start gap-2.5 text-[14px] leading-snug text-ink-2">
                    <ShieldCheckIcon size={16} className="mt-0.5 shrink-0 text-accent-ink" />
                    {message}
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      </Section>
    </div>
  )
}

/* ------------------------------------------------------------------ outage */

const OUTAGE_ICONS: Record<OutageFeatureKey, IconComponent> = {
  hours: BatteryIcon,
  essential: LockIcon,
  simulate: RefreshIcon,
}

function OutageSection() {
  const t = safetyContent
  return (
    <Section id="outage" className="grid items-center gap-12 lg:grid-cols-2 lg:gap-20">
      <div>
        <SectionHeading eyebrow={t.outage.eyebrow} title={t.outage.title} body={t.outage.body} />
        <ul className="mt-10 space-y-6">
          {t.outage.features.map((feature) => (
            <li key={feature.key} className="flex gap-4">
              <ChromeBadge icon={OUTAGE_ICONS[feature.key]} size="sm" />
              <div>
                <h3 className="text-[16px] font-medium text-ink">{feature.title}</h3>
                <p className="mt-1 text-[14px] leading-relaxed text-ink-2">{feature.body}</p>
              </div>
            </li>
          ))}
        </ul>
      </div>

      <Reveal>
        <div aria-hidden className={cn(CARD, 'mx-auto w-full max-w-[520px] p-5 sm:p-7')}>
          <div className="flex items-center justify-between gap-3">
            <p className="eyebrow">{t.outageCard.title}</p>
            <IllustrativeTag>{t.outageCard.tag}</IllustrativeTag>
          </div>
          <p className="mt-5 flex items-center gap-2.5 text-[15px] text-ink">
            <span className="size-2 shrink-0 rounded-full bg-success shadow-[0_0_0_4px_rgba(61,190,139,0.18)]" />
            {t.outageCard.status}
          </p>
          <div className="mt-6 rounded-[16px] border border-line bg-bg/60 p-4 [border-top-color:var(--color-volta)]">
            <p className="text-[12px] tracking-[0.04em] text-mute uppercase">{t.outageCard.backupLabel}</p>
            <p className="mt-1 font-mono text-[28px] text-ink tabular sm:text-[32px]">
              {t.outageCard.backupValue}
            </p>
          </div>
          <div className="mt-4">
            <p className="text-[12px] tracking-[0.04em] text-mute uppercase">{t.outageCard.essentialLabel}</p>
            <div className="mt-2 flex flex-wrap gap-2">
              {t.outageCard.essential.map((load) => (
                <span
                  key={load}
                  className="inline-flex items-center gap-1.5 rounded-full border border-line bg-surface-2/60 px-3 py-1.5 text-[13px] text-ink"
                >
                  <LockIcon size={13} className="text-accent-ink" />
                  {load}
                </span>
              ))}
            </div>
          </div>
          <span className="mt-6 inline-flex h-10 items-center gap-2 rounded-[12px] border border-line-strong px-4 text-[13px] text-ink">
            <AlertIcon size={15} />
            {t.outageCard.action}
          </span>
        </div>
      </Reveal>
    </Section>
  )
}

/* ------------------------------------------------------------------ privacy */

function ConsentDemo() {
  const t = safetyContent
  const [consent, setConsent] = useState<Record<ConsentKey, boolean>>(() => ({ ...CONSENT_DEFAULTS }))
  const headingId = useId()

  return (
    <section aria-labelledby={headingId} className={cn(CARD, 'p-5 sm:p-6')}>
      <div className="flex items-center justify-between gap-3">
        <h3 id={headingId} className="text-[17px] font-medium text-ink">
          {t.consent.title}
        </h3>
        <IllustrativeTag>{t.consent.tag}</IllustrativeTag>
      </div>
      <p className="mt-1.5 text-[13px] text-mute">{t.consent.note}</p>
      <ul className="mt-4 divide-y divide-line">
        {t.consent.items.map((item) => (
          <li key={item.key} className="flex items-center justify-between gap-4 py-4 last:pb-0">
            <div className="min-w-0">
              <p className="text-[14px] font-medium text-ink">{item.label}</p>
              <p className="mt-0.5 text-[13px] text-ink-2">{item.body}</p>
            </div>
            <Toggle
              checked={consent[item.key]}
              onChange={(next) => setConsent((prev) => ({ ...prev, [item.key]: next }))}
              label={item.label}
            />
          </li>
        ))}
      </ul>
    </section>
  )
}

/**
 * Roles table. Real table semantics on every width; below `md` the rows restyle as stacked cards,
 * so explicit ARIA roles keep the table exposed to assistive tech after the display change.
 */
function RolesTable() {
  const t = safetyContent
  const cols = t.roles.columns
  return (
    <div className={cn(CARD, 'overflow-hidden')}>
      <table role="table" className="w-full border-collapse text-left max-md:block">
        <caption className="sr-only">{t.roles.caption}</caption>
        <thead role="rowgroup" className="max-md:sr-only">
          <tr role="row" className="border-b border-line bg-surface-2/50">
            {[cols.role, cols.see, cols.do].map((label) => (
              <th
                key={label}
                role="columnheader"
                scope="col"
                className="px-6 py-4 text-[12px] font-medium tracking-[0.04em] text-mute uppercase"
              >
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody role="rowgroup" className="max-md:block">
          {t.roles.rows.map((row) => (
            <tr
              key={row.key}
              role="row"
              className={cn(
                'border-b border-line last:border-b-0 max-md:block max-md:px-5 max-md:py-5',
                row.highlight && 'bg-volta/[0.06]',
              )}
            >
              <th
                role="rowheader"
                scope="row"
                className="px-6 py-5 align-top text-[15px] font-medium text-ink max-md:block max-md:p-0"
              >
                <span className="flex items-center gap-2">
                  {row.role}
                  {row.highlight && <EyeIcon size={15} className="text-accent-ink" />}
                </span>
              </th>
              <td
                role="cell"
                className="px-6 py-5 align-top text-[14px] leading-relaxed text-ink-2 max-md:mt-3 max-md:block max-md:p-0"
              >
                <span
                  aria-hidden
                  className="block text-[11.5px] tracking-[0.04em] text-mute uppercase md:hidden"
                >
                  {cols.see}
                </span>
                {row.see}
              </td>
              <td
                role="cell"
                className="px-6 py-5 align-top text-[14px] leading-relaxed text-ink-2 max-md:mt-3 max-md:block max-md:p-0"
              >
                <span
                  aria-hidden
                  className="block text-[11.5px] tracking-[0.04em] text-mute uppercase md:hidden"
                >
                  {cols.do}
                </span>
                {row.do}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

const RIGHT_ICONS: Record<DataRightKey, IconComponent> = {
  download: DownloadIcon,
  delete: TrashIcon,
  documents: FileIcon,
}

const FRESHNESS_DOT: Record<FreshnessTone, string> = {
  live: 'bg-success',
  stale: 'bg-solar',
  offline: 'bg-steel',
}

function PrivacySection() {
  const t = safetyContent
  return (
    <div className="bg-page">
      <Section id="privacy">
        <div className="grid gap-12 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] lg:gap-20">
          <div>
            <SectionHeading eyebrow={t.privacy.eyebrow} title={t.privacy.title} body={t.privacy.body} />
            <ul className="mt-10 grid gap-4 sm:grid-cols-3 lg:grid-cols-1 xl:grid-cols-3">
              {t.dataRights.map((right) => {
                const Icon = RIGHT_ICONS[right.key]
                return (
                  <li key={right.key} className="rounded-[20px] border border-line p-5">
                    <Icon size={20} className="text-accent-ink" />
                    <h3 className="mt-4 text-[15px] font-medium text-ink">{right.title}</h3>
                    <p className="mt-1.5 text-[13.5px] leading-relaxed text-ink-2">{right.body}</p>
                  </li>
                )
              })}
            </ul>
          </div>
          <Reveal>
            <ConsentDemo />
          </Reveal>
        </div>

        <div className="mt-20">
          <div className="flex items-start gap-4">
            <ChromeBadge icon={UsersIcon} size="sm" />
            <div>
              <h3 className="font-display text-[24px] leading-tight font-semibold tracking-[-0.02em] text-ink sm:text-[28px]">
                {t.roles.title}
              </h3>
              <p className="mt-2 text-[15px] leading-relaxed text-ink-2">{t.roles.body}</p>
            </div>
          </div>
          <div className="mt-8">
            <RolesTable />
          </div>
        </div>

        <div className="mt-20 grid items-center gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)] lg:gap-16">
          <div>
            <h3 className="font-display text-[24px] leading-tight font-semibold tracking-[-0.02em] text-ink sm:text-[28px]">
              {t.honestData.title}
            </h3>
            <p className="mt-2 text-[15px] leading-relaxed text-ink-2">{t.honestData.body}</p>
          </div>
          <div className={cn(CARD, 'p-5 sm:p-6')}>
            <div className="flex justify-end">
              <IllustrativeTag>{t.honestData.tag}</IllustrativeTag>
            </div>
            <ul className="mt-3 space-y-2.5">
              {t.honestData.states.map((state) => (
                <li
                  key={state.key}
                  className="flex items-start gap-3 rounded-[12px] border border-line bg-bg/50 px-4 py-3 font-mono text-[12.5px] leading-snug text-ink-2"
                >
                  <span className={cn('mt-1 size-2 shrink-0 rounded-full', FRESHNESS_DOT[state.tone])} />
                  {state.text}
                </li>
              ))}
            </ul>
          </div>
        </div>
      </Section>
    </div>
  )
}

/* ------------------------------------------------------------------ FAQ */

function SafetyFaq() {
  const t = safetyContent
  const [open, setOpen] = useState<number | null>(0)
  const baseId = useId()

  return (
    <Section id="faq" className="grid gap-12 lg:grid-cols-[1fr_1.4fr] lg:gap-20">
      <SectionHeading eyebrow={t.faq.eyebrow} title={t.faq.title} />
      <ul className="divide-y divide-line border-y border-line">
        {t.faq.items.map((item, i) => {
          const expanded = open === i
          const buttonId = `${baseId}-button-${i}`
          const panelId = `${baseId}-panel-${i}`
          return (
            <li key={item.q}>
              <h3>
                <button
                  id={buttonId}
                  type="button"
                  aria-expanded={expanded}
                  aria-controls={panelId}
                  onClick={() => setOpen(expanded ? null : i)}
                  className="flex min-h-16 w-full items-center justify-between gap-6 py-5 text-left text-[16px] font-medium text-ink"
                >
                  {item.q}
                  <PlusIcon
                    size={18}
                    className={cn(
                      'shrink-0 text-mute transition-transform duration-300',
                      expanded && 'rotate-45 text-volta-ink',
                    )}
                  />
                </button>
              </h3>
              <div
                id={panelId}
                role="region"
                aria-labelledby={buttonId}
                hidden={!expanded}
                className="pr-10 pb-6 text-[15px] leading-relaxed text-ink-2"
              >
                {item.a}
              </div>
            </li>
          )
        })}
      </ul>
    </Section>
  )
}

/* ------------------------------------------------------------------ page */

export default function SafetyPage() {
  const t = safetyContent
  return (
    <MarketingLayout title="Safety & privacy">
      <PageHero
        eyebrow={t.hero.eyebrow}
        title={t.hero.title}
        body={<p>{t.hero.body}</p>}
        aside={<KillSwitchDemo />}
      />
      <ModesSection />
      <SafetyLayersSection />
      <OutageSection />
      <PrivacySection />
      <SafetyFaq />
    </MarketingLayout>
  )
}
