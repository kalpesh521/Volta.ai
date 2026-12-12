import type { ComponentType } from 'react'
import { Link } from 'react-router'
import { ButtonLink } from '@/components/ui/Button'
import { GlassCard } from '@/components/ui/GlassCard'
import {
  AlertIcon,
  ArrowRightIcon,
  BellIcon,
  ChartIcon,
  ChatIcon,
  CheckIcon,
  ChevronDownIcon,
  CloseIcon,
  EyeIcon,
  FileIcon,
  HomeIcon,
  LockIcon,
  PlusIcon,
  RefreshIcon,
  RupeeIcon,
  ShieldCheckIcon,
} from '@/components/ui/icons'
import {
  howItWorksContent,
  type DailyItem,
  type DailyKey,
  type Freshness,
  type FreshnessState,
  type Step,
  type SystemType,
} from '@/content/marketing/howItWorks'
import { Reveal } from '@/features/landing/sections/Reveal'
import { Section, SectionHeading } from '@/features/landing/sections/SectionHeading'
import { cn } from '@/lib/cn'
import { MarketingLayout } from '../MarketingLayout'
import { PageHero } from '../PageHero'

type IconComponent = ComponentType<{ size?: number; className?: string }>

/* ------------------------------------------------------------------ */
/* Hero                                                                */
/* ------------------------------------------------------------------ */

function IllustrativeTag() {
  const t = howItWorksContent
  return (
    <span className="rounded-full border border-line px-2.5 py-0.5 font-mono text-[10px] tracking-[0.04em] text-mute uppercase">
      {t.reviewMock.illustrative}
    </span>
  )
}

/** Decorative mock of the onboarding "Review & finish" card. Hidden from assistive tech. */
function ReviewMock() {
  const t = howItWorksContent
  return (
    <GlassCard aria-hidden className="relative overflow-hidden p-5 sm:p-7">
      <div className="pointer-events-none absolute -top-28 -right-28 size-64 rounded-full bg-volta/15 blur-3xl" />
      <div className="relative flex items-center justify-between gap-3">
        <p className="font-display text-[18px] font-medium tracking-[-0.01em] text-ink">
          {t.reviewMock.label}
        </p>
        <IllustrativeTag />
      </div>

      <dl className="relative mt-5 divide-y divide-line border-y border-line">
        {t.reviewMock.rows.map((row) => (
          <div key={row.key} className="flex items-center justify-between gap-4 py-3">
            <div className="min-w-0">
              <dt className="text-[11px] tracking-[0.04em] text-mute uppercase">{row.label}</dt>
              <dd className="mt-0.5 truncate font-mono text-[13px] text-ink tabular">{row.detail}</dd>
            </div>
            <span className="shrink-0 text-[12px] text-accent-ink">{t.reviewMock.editLabel}</span>
          </div>
        ))}
      </dl>

      <p className="relative mt-4 text-[11px] tracking-[0.04em] text-mute uppercase">
        {t.reviewMock.appliancesLabel}
      </p>
      <ul className="relative mt-2 flex flex-wrap gap-1.5">
        {t.reviewMock.appliances.map((appliance) => (
          <li
            key={appliance.name}
            className={cn(
              'inline-flex max-w-full items-center gap-1.5 rounded-full px-2.5 py-1 text-[12px]',
              appliance.critical ? 'bg-volta/15 text-accent-ink' : 'border border-line text-ink-2',
            )}
          >
            {appliance.critical && <LockIcon size={12} />}
            {appliance.name}
            {appliance.critical && <span className="text-mute">· {t.reviewMock.criticalLabel}</span>}
          </li>
        ))}
      </ul>

      {/* Muted on purpose: a mock button must not compete with the hero's real "Get started". */}
      <div className="relative mt-6 flex h-11 items-center justify-center rounded-[14px] border border-line-strong text-[14px] font-medium text-ink-2">
        {t.reviewMock.cta}
      </div>
    </GlassCard>
  )
}

/* ------------------------------------------------------------------ */
/* Three steps                                                         */
/* ------------------------------------------------------------------ */

function StepBadge({ step }: { step: Step['step'] }) {
  return (
    <span className="grid size-12 shrink-0 place-items-center rounded-full border border-line-strong bg-bg font-mono text-[13px] font-medium text-ink">
      {step}
    </span>
  )
}

function PointList({ points }: { points: readonly string[] }) {
  return (
    <ul className="space-y-3">
      {points.map((point) => (
        <li key={point} className="flex gap-3 text-[15px] leading-relaxed text-ink-2">
          <span className="mt-1 grid size-5 shrink-0 place-items-center rounded-full bg-volta/15 text-accent-ink">
            <CheckIcon size={12} />
          </span>
          {point}
        </li>
      ))}
    </ul>
  )
}

function OnboardingList() {
  const t = howItWorksContent
  return (
    <ol className="divide-y divide-line">
      {t.onboardingSteps.map((item, i) => (
        <li key={item.key} className="grid grid-cols-[28px_minmax(0,1fr)] gap-3 py-4 first:pt-0 last:pb-0">
          <span className="pt-0.5 font-mono text-[12px] text-mute tabular">
            {String(i + 1).padStart(2, '0')}
          </span>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <h4 className="text-[15px] font-medium text-ink">{item.title}</h4>
              {item.onlyFor && (
                <span className="rounded-full border border-line px-2 py-0.5 text-[11px] text-mute">
                  {item.onlyFor}
                </span>
              )}
            </div>
            <ul className="mt-2 flex flex-wrap gap-1.5">
              {item.fields.map((field) => (
                <li key={field} className="rounded-full bg-surface-2/70 px-2.5 py-1 text-[12px] text-ink-2">
                  {field}
                </li>
              ))}
            </ul>
            {item.note && (
              <p className="mt-2 flex items-start gap-1.5 text-[13px] text-ink-2">
                {item.key === 'appliances' && (
                  <LockIcon size={14} className="mt-0.5 shrink-0 text-accent-ink" />
                )}
                {item.note}
              </p>
            )}
          </div>
        </li>
      ))}
    </ol>
  )
}

function StepRow({ item, index }: { item: Step; index: number }) {
  const t = howItWorksContent
  const isSetup = item.step === '02'
  return (
    <li className="relative grid grid-cols-[48px_minmax(0,1fr)] gap-4 sm:gap-6 lg:grid-cols-[48px_minmax(0,0.9fr)_minmax(0,1.1fr)] lg:gap-10">
      <StepBadge step={item.step} />
      <Reveal delay={index * 0.05} className="min-w-0 lg:pt-1.5">
        <div className="flex flex-wrap items-center gap-3">
          <h3 className="font-display text-[24px] leading-tight font-medium tracking-[-0.02em] text-ink sm:text-[28px]">
            {item.title}
          </h3>
          {item.duration && (
            <span className="rounded-full bg-volta/15 px-2.5 py-0.5 font-mono text-[12px] text-accent-ink">
              {item.duration}
            </span>
          )}
        </div>
        <p className="mt-3 max-w-[520px] text-[16px] leading-relaxed text-ink-2">{item.body}</p>
      </Reveal>
      <Reveal delay={index * 0.05 + 0.08} className="col-start-2 min-w-0 lg:col-start-3">
        <GlassCard className="p-5 sm:p-7">
          {isSetup ? (
            <>
              <p className="eyebrow mb-5">{t.stepsSection.onboardingLabel}</p>
              <OnboardingList />
            </>
          ) : (
            <PointList points={item.points} />
          )}
        </GlassCard>
      </Reveal>
    </li>
  )
}

function StepsSection() {
  const t = howItWorksContent
  return (
    <Section id="steps" className="pt-8 lg:pt-12">
      <SectionHeading
        eyebrow={t.stepsSection.eyebrow}
        title={t.stepsSection.title}
        body={t.stepsSection.body}
      />
      <div className="relative mt-12 lg:mt-16">
        <div aria-hidden className="absolute top-6 bottom-6 left-6 w-px bg-line-strong" />
        <ol className="space-y-12 lg:space-y-16">
          {t.steps.map((item, i) => (
            <StepRow key={item.step} item={item} index={i} />
          ))}
        </ol>
      </div>
    </Section>
  )
}

/* ------------------------------------------------------------------ */
/* Every day                                                           */
/* ------------------------------------------------------------------ */

const DAILY_ICONS: Record<DailyKey, IconComponent> = {
  watch: EyeIcon,
  explain: ChatIcon,
  predict: ChartIcon,
  save: RupeeIcon,
  act: ShieldCheckIcon,
  alert: BellIcon,
  report: FileIcon,
}

function TextLink({ href, label }: { href: string; label: string }) {
  return (
    <Link
      to={href}
      className="group/link inline-flex items-center gap-1.5 text-[14px] font-medium text-accent-ink hover:underline hover:underline-offset-4"
    >
      {label}
      <ArrowRightIcon
        size={14}
        className="transition-transform duration-300 group-hover/link:translate-x-0.5"
      />
    </Link>
  )
}

/** Seven cards: the first spans two columns so the 2- and 4-column grids fill without a gap. */
function DailyCard({ item, index }: { item: DailyItem; index: number }) {
  const Icon = DAILY_ICONS[item.key]
  return (
    <li className={cn('min-w-0', index === 0 && 'sm:col-span-2')}>
      <Reveal delay={(index % 4) * 0.06} className="h-full">
        <article className="glass flex h-full flex-col rounded-[20px] p-6">
          <div className="flex items-center gap-3">
            <span className="grid size-10 shrink-0 place-items-center rounded-full border border-line text-accent-ink">
              <Icon size={18} />
            </span>
            <p className="eyebrow">{item.verb}</p>
          </div>
          <h3 className="mt-5 font-display text-[20px] leading-tight font-medium tracking-[-0.02em] text-ink">
            {item.title}
          </h3>
          <p className="mt-2 max-w-[520px] text-[14px] leading-relaxed text-ink-2">{item.body}</p>
          {item.link && (
            <div className="mt-auto pt-5">
              <TextLink href={item.link.href} label={item.link.label} />
            </div>
          )}
        </article>
      </Reveal>
    </li>
  )
}

function DailySection() {
  const t = howItWorksContent
  return (
    <Section id="every-day" className="border-t border-line">
      <SectionHeading
        eyebrow={t.dailySection.eyebrow}
        title={t.dailySection.title}
        body={t.dailySection.body}
      />
      <ul className="mt-12 grid gap-4 sm:grid-cols-2 lg:mt-16 lg:grid-cols-4">
        {t.daily.map((item, i) => (
          <DailyCard key={item.key} item={item} index={i} />
        ))}
      </ul>
      <div className="mt-8 flex flex-wrap items-center gap-2">
        <p id="daily-soon" className="text-[13px] text-mute">
          {t.dailySection.soonLabel}:
        </p>
        <ul aria-labelledby="daily-soon" className="flex flex-wrap gap-2">
          {t.dailySection.soon.map((item) => (
            <li
              key={item}
              className="rounded-full border border-dashed border-line-strong px-2.5 py-0.5 text-[12px] text-ink-2"
            >
              {item}
            </li>
          ))}
        </ul>
      </div>
    </Section>
  )
}

/* ------------------------------------------------------------------ */
/* Data honesty                                                        */
/* ------------------------------------------------------------------ */

const FRESHNESS_STYLE: Record<FreshnessState, { Icon: IconComponent; badge: string; dot: string }> = {
  live: { Icon: CheckIcon, badge: 'bg-success/15', dot: 'bg-success' },
  stale: { Icon: RefreshIcon, badge: 'bg-solar/20', dot: 'bg-solar' },
  offline: { Icon: AlertIcon, badge: 'bg-danger/15', dot: 'bg-danger' },
}

function FreshnessCard({ item }: { item: Freshness }) {
  const { Icon, badge, dot } = FRESHNESS_STYLE[item.state]
  return (
    <li className="app-card flex flex-col gap-4 p-5 sm:p-6">
      <span
        className={cn(
          'inline-flex w-fit items-center gap-2 rounded-full px-3 py-1 font-mono text-[12px] text-ink',
          badge,
        )}
      >
        <span
          aria-hidden
          className={cn('size-2 rounded-full', dot, item.state === 'live' && 'animate-pulse')}
        />
        {item.badge}
      </span>
      <div className="flex items-start gap-3">
        <Icon size={18} className="mt-0.5 shrink-0 text-ink-2" />
        <div>
          <h3 className="text-[16px] font-medium text-ink">{item.title}</h3>
          <p className="mt-1 text-[14px] leading-relaxed text-ink-2">{item.body}</p>
        </div>
      </div>
    </li>
  )
}

function HonestySection() {
  const t = howItWorksContent
  return (
    <Section
      id="data-honesty"
      className="grid gap-12 border-t border-line lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)] lg:gap-20"
    >
      <div>
        <SectionHeading
          eyebrow={t.honestySection.eyebrow}
          title={t.honestySection.title}
          body={t.honestySection.body}
        />
        <div className="mt-8 max-w-[560px] border-l-2 border-volta/60 pl-5">
          <p className="text-[14px] font-medium text-ink">{t.honestySection.checksTitle}</p>
          <ul className="mt-3 space-y-2">
            {t.honestySection.checks.map((check) => (
              <li key={check} className="text-[14px] leading-relaxed text-ink-2">
                {check}
              </li>
            ))}
          </ul>
        </div>
      </div>
      <Reveal className="min-w-0">
        <ul className="grid gap-4">
          {t.freshness.map((item) => (
            <FreshnessCard key={item.state} item={item} />
          ))}
        </ul>
        <p className="mt-5 text-[13px] leading-relaxed text-mute">{t.honestySection.footnote}</p>
      </Reveal>
    </Section>
  )
}

/* ------------------------------------------------------------------ */
/* System types                                                        */
/* ------------------------------------------------------------------ */

function AskRow({ label, asked }: { label: string; asked: boolean }) {
  const t = howItWorksContent
  return (
    <li className="flex items-center justify-between gap-3 py-2.5 text-[14px]">
      <span className="text-ink-2">{label}</span>
      <span
        className={cn(
          'inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[12px]',
          asked ? 'bg-volta/15 text-accent-ink' : 'border border-line text-mute',
        )}
      >
        {asked ? <CheckIcon size={12} /> : <CloseIcon size={12} />}
        {asked ? t.systemsSection.askedLabel : t.systemsSection.skippedLabel}
      </span>
    </li>
  )
}

function SystemCard({ system, index }: { system: SystemType; index: number }) {
  const t = howItWorksContent
  return (
    <li className="min-w-0">
      <Reveal delay={index * 0.08} className="h-full">
        <GlassCard className="flex h-full flex-col p-6 lg:p-7">
          <h3 className="font-display text-[24px] leading-tight font-medium tracking-[-0.02em] text-ink">
            {system.name}
          </h3>
          <p className="mt-3 text-[14px] leading-relaxed text-ink-2">{system.body}</p>
          <ul className="mt-auto divide-y divide-line border-t border-line pt-1">
            <AskRow label={t.systemsSection.batteryLabel} asked={system.asks.battery} />
            <AskRow label={t.systemsSection.gridLabel} asked={system.asks.grid} />
          </ul>
        </GlassCard>
      </Reveal>
    </li>
  )
}

function SystemsSection() {
  const t = howItWorksContent
  return (
    <Section id="system-types" className="border-t border-line">
      <SectionHeading
        eyebrow={t.systemsSection.eyebrow}
        title={t.systemsSection.title}
        body={t.systemsSection.body}
        align="center"
      />
      <ul className="mt-12 grid gap-4 md:grid-cols-3 lg:mt-16 lg:gap-6">
        {t.systemTypes.map((system, i) => (
          <SystemCard key={system.key} system={system} index={i} />
        ))}
      </ul>
    </Section>
  )
}

/* ------------------------------------------------------------------ */
/* Several homes                                                       */
/* ------------------------------------------------------------------ */

/** Decorative mock of the top-bar home switcher, open. Hidden from assistive tech; the copy beside it says it all. */
function HomeSwitcherMock() {
  const t = howItWorksContent
  const { homesMock } = t
  const current = homesMock.homes.find((home) => home.primary) ?? homesMock.homes[0]
  return (
    <GlassCard aria-hidden className="relative overflow-hidden p-5 sm:p-7">
      <div className="pointer-events-none absolute -bottom-28 -left-28 size-64 rounded-full bg-volta/10 blur-3xl" />
      <div className="relative flex items-center justify-between gap-3">
        <p className="font-display text-[18px] font-medium tracking-[-0.01em] text-ink">{homesMock.label}</p>
        <IllustrativeTag />
      </div>

      <div className="relative mt-5 flex h-11 items-center gap-2.5 rounded-[14px] border border-line-strong bg-bg/60 px-3.5">
        <HomeIcon size={16} className="shrink-0 text-accent-ink" />
        <span className="min-w-0 truncate text-[14px] font-medium text-ink">{current?.name}</span>
        <ChevronDownIcon size={16} className="ml-auto shrink-0 rotate-180 text-mute" />
      </div>

      <ul className="relative mt-2 divide-y divide-line rounded-[14px] border border-line bg-surface/60">
        {homesMock.homes.map((home) => (
          <li key={home.name} className="flex items-center gap-3 px-3.5 py-3">
            <span
              className={cn(
                'grid size-8 shrink-0 place-items-center rounded-full border',
                home.primary ? 'border-volta/50 text-accent-ink' : 'border-line text-mute',
              )}
            >
              <HomeIcon size={14} />
            </span>
            <div className="min-w-0 flex-1">
              <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[14px] text-ink">
                {home.name}
                {home.primary && (
                  <span className="rounded-full bg-volta/15 px-2 py-0.5 text-[11px] text-accent-ink">
                    {homesMock.primaryLabel}
                  </span>
                )}
              </p>
              <p className="mt-0.5 truncate font-mono text-[12px] text-mute">{home.detail}</p>
            </div>
            {home === current && <CheckIcon size={16} className="shrink-0 text-accent-ink" />}
          </li>
        ))}
        <li className="flex items-center gap-3 px-3.5 py-3 text-[14px] text-ink-2">
          <span className="grid size-8 shrink-0 place-items-center rounded-full border border-dashed border-line-strong">
            <PlusIcon size={14} />
          </span>
          {homesMock.addLabel}
        </li>
      </ul>
    </GlassCard>
  )
}

function HomesSection() {
  const t = howItWorksContent
  return (
    <Section
      id="several-homes"
      className="grid items-center gap-12 border-t border-line lg:grid-cols-[minmax(0,1.1fr)_minmax(0,0.9fr)] lg:gap-20"
    >
      <div>
        <SectionHeading
          eyebrow={t.homesSection.eyebrow}
          title={t.homesSection.title}
          body={t.homesSection.body}
        />
        <div className="mt-8 max-w-[560px]">
          <PointList points={t.homesSection.points} />
        </div>
      </div>
      <Reveal className="mx-auto w-full max-w-[460px] min-w-0">
        <HomeSwitcherMock />
      </Reveal>
    </Section>
  )
}

/* ------------------------------------------------------------------ */
/* Page                                                                */
/* ------------------------------------------------------------------ */

export default function HowItWorksPage() {
  const t = howItWorksContent
  return (
    <MarketingLayout title="How it works">
      <PageHero
        eyebrow={t.hero.eyebrow}
        title={
          <>
            {t.hero.titleLead} <span className="text-sunrise">{t.hero.titleAccent}</span>
          </>
        }
        body={<p>{t.hero.body}</p>}
        actions={
          <ButtonLink href={t.hero.primary.href} size="lg" icon={<ArrowRightIcon size={16} />}>
            {t.hero.primary.label}
          </ButtonLink>
        }
        aside={<ReviewMock />}
      />
      <StepsSection />
      <DailySection />
      <HonestySection />
      <SystemsSection />
      <HomesSection />
    </MarketingLayout>
  )
}
