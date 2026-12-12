import { useEffect, type ComponentType, type MouseEvent } from 'react'
import { useLocation, useNavigate } from 'react-router'
import { ButtonLink } from '@/components/ui/Button'
import {
  ArrowRightIcon,
  BellIcon,
  BoltIcon,
  ChartIcon,
  CheckIcon,
  CloseIcon,
  EyeIcon,
  GearIcon,
  GridIcon,
  LockIcon,
  RefreshIcon,
  ShieldIcon,
} from '@/components/ui/icons'
import {
  INSTALLERS_FORM_ID,
  installersContent,
  type MaintainFeatureKey,
  type Severity,
} from '@/content/marketing/installers'
import { Reveal } from '@/features/landing/sections/Reveal'
import { Section, SectionHeading } from '@/features/landing/sections/SectionHeading'
import { ContactForm } from '@/features/support/ContactForm'
import { cn } from '@/lib/cn'
import { MarketingLayout } from '../MarketingLayout'
import { PageHero } from '../PageHero'

type IconType = ComponentType<{ size?: number; className?: string }>

const PARTNER_TOPIC = 'installer'

const SEVERITY_DOT: Record<Severity, string> = {
  high: 'bg-danger',
  medium: 'bg-volta',
  low: 'bg-steel',
}

const SEVERITY_TEXT: Record<Severity, string> = {
  high: 'text-danger-ink',
  medium: 'text-volta-ink',
  low: 'text-mute',
}

const STEP_ICONS: readonly IconType[] = [ShieldIcon, EyeIcon, LockIcon]

const FEATURE_ICONS: Record<MaintainFeatureKey, IconType> = {
  alerts: BellIcon,
  anomalies: ChartIcon,
  faults: GearIcon,
  sensors: RefreshIcon,
  balance: BoltIcon,
}

function scrollToForm() {
  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  document
    .getElementById(INSTALLERS_FORM_ID)
    ?.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' })
}

/**
 * Pre-selects the "installer" topic on the contact form (ContactForm reads `?topic=`), keeping any
 * hash, and honours a `#partner-form` deep link once the page has rendered.
 */
function usePartnerTopic() {
  const location = useLocation()
  const navigate = useNavigate()
  const hasTopic = new URLSearchParams(location.search).has('topic')

  useEffect(() => {
    if (hasTopic) return
    const search = new URLSearchParams(location.search)
    search.set('topic', PARTNER_TOPIC)
    void navigate(
      { pathname: location.pathname, search: `?${search.toString()}`, hash: location.hash },
      { replace: true, preventScrollReset: true },
    )
  }, [hasTopic, location.pathname, location.search, location.hash, navigate])

  useEffect(() => {
    if (location.hash !== `#${INSTALLERS_FORM_ID}`) return
    const frame = requestAnimationFrame(scrollToForm)
    return () => cancelAnimationFrame(frame)
    // Only on first render: later hash changes are handled by the browser.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
}

export default function InstallersPage() {
  usePartnerTopic()
  const t = installersContent

  const onPartnerClick = (event: MouseEvent<HTMLAnchorElement>) => {
    event.preventDefault()
    scrollToForm()
  }

  return (
    <MarketingLayout cta={false} title="For installers">
      <PageHero
        eyebrow={t.hero.eyebrow}
        title={t.hero.title}
        body={<p>{t.hero.body}</p>}
        actions={
          <>
            <ButtonLink
              href={`#${INSTALLERS_FORM_ID}`}
              onClick={onPartnerClick}
              size="lg"
              icon={<ArrowRightIcon size={16} />}
            >
              {t.hero.primaryCta}
            </ButtonLink>
            <ButtonLink
              href={t.hero.secondaryCta.href}
              variant="secondary"
              size="lg"
              icon={<ShieldIcon size={16} />}
            >
              {t.hero.secondaryCta.label}
            </ButtonLink>
          </>
        }
        aside={<HeroPreview />}
      />

      <ScopeSection />
      <AccessFlowSection />
      <MaintainSection />
      <ComingSoonSection />
      <PartnerSection />
    </MarketingLayout>
  )
}

/** Decorative mock of the installer view, built from the brief's example alerts. */
function HeroPreview() {
  const t = installersContent
  return (
    <div
      aria-hidden
      className="relative mx-auto w-full max-w-[520px] rounded-[22px] border border-line bg-surface [background-image:var(--t-card-bg)] p-5 shadow-card sm:p-6"
    >
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <span className="grid size-10 shrink-0 place-items-center rounded-[12px] bg-volta/10 text-volta-ink">
            <GridIcon size={20} />
          </span>
          <div>
            <p className="text-[14px] font-medium text-ink">{t.heroPreview.title}</p>
            <p className="text-[12px] text-mute">{t.heroPreview.caption}</p>
          </div>
        </div>
        <span className="rounded-full border border-line bg-chip px-2.5 py-1 text-[11px] text-mute">
          {t.heroPreview.illustrative}
        </span>
      </div>
      <div className="mt-5 space-y-2.5">
        {t.exampleAlerts.map((alert) => (
          <AlertRow key={alert.title} severity={alert.severity} title={alert.title} meta={alert.meta} />
        ))}
      </div>
      <div className="mt-5 grid grid-cols-2 gap-2.5 text-[12px]">
        {t.accessScope.cannotSee.items.slice(0, 2).map((item) => (
          <div
            key={item}
            className="flex min-w-0 items-center gap-2 rounded-[12px] border border-dashed border-line px-3 py-2 text-mute"
          >
            <LockIcon size={13} className="shrink-0" />
            <span className="min-w-0 leading-snug">{item}</span>
          </div>
        ))}
      </div>
    </div>
  )
}

function AlertRow({ severity, title, meta }: { severity: Severity; title: string; meta: string }) {
  const t = installersContent
  return (
    <div className="flex items-center gap-3 rounded-[14px] border border-line bg-surface/60 px-3.5 py-3">
      <span className={cn('size-2 shrink-0 rounded-full', SEVERITY_DOT[severity])} />
      <div className="min-w-0 flex-1">
        <p className="text-[13px] leading-snug font-medium text-ink">{title}</p>
        <p className="text-[12px] text-mute">{meta}</p>
      </div>
      <span className={cn('shrink-0 text-[11px] font-medium', SEVERITY_TEXT[severity])}>
        {t.severityLabels[severity]}
      </span>
    </div>
  )
}

function ScopeSection() {
  const t = installersContent
  return (
    <Section className="border-t border-line">
      <Reveal>
        <SectionHeading
          eyebrow={t.accessScope.eyebrow}
          title={t.accessScope.title}
          body={t.accessScope.body}
        />
      </Reveal>
      <div className="mt-12 grid gap-4 md:grid-cols-2 lg:gap-6">
        <Reveal>
          <ScopeCard title={t.accessScope.canSee.title} items={t.accessScope.canSee.items} allowed />
        </Reveal>
        <Reveal delay={0.08}>
          <ScopeCard
            title={t.accessScope.cannotSee.title}
            items={t.accessScope.cannotSee.items}
            allowed={false}
          />
        </Reveal>
      </div>
      <Reveal delay={0.12}>
        <p className="mt-6 flex items-start gap-3 rounded-[18px] border border-line bg-surface/60 p-5 text-[14px] leading-relaxed text-ink-2">
          <GearIcon size={18} className="mt-0.5 shrink-0 text-volta-ink" />
          <span>
            <span className="font-medium text-ink">{t.accessScope.role.title}: </span>
            {t.accessScope.role.body}
          </span>
        </p>
      </Reveal>
    </Section>
  )
}

function ScopeCard({ title, items, allowed }: { title: string; items: readonly string[]; allowed: boolean }) {
  const Icon = allowed ? CheckIcon : CloseIcon
  return (
    <div className="h-full rounded-[20px] border border-line p-6 sm:p-8">
      <h3 className="text-[15px] font-medium text-ink">{title}</h3>
      <ul className="mt-5 space-y-4 text-[15px] text-ink-2">
        {items.map((item) => (
          <li key={item} className="flex items-center gap-3">
            <span
              aria-hidden
              className={cn(
                'grid size-7 shrink-0 place-items-center rounded-full',
                allowed ? 'bg-success/12 text-success-ink' : 'bg-danger/12 text-danger-ink',
              )}
            >
              <Icon size={15} />
            </span>
            {item}
          </li>
        ))}
      </ul>
    </div>
  )
}

function AccessFlowSection() {
  const t = installersContent
  return (
    <Section className="border-t border-line">
      <Reveal>
        <SectionHeading eyebrow={t.accessFlow.eyebrow} title={t.accessFlow.title} body={t.accessFlow.body} />
      </Reveal>
      <ol className="mt-12 grid gap-4 md:grid-cols-3 lg:gap-6">
        {t.accessFlow.steps.map((step, index) => {
          const Icon = STEP_ICONS[index] ?? ShieldIcon
          return (
            <li key={step.title}>
              <Reveal delay={index * 0.08} className="h-full">
                <div className="flex h-full flex-col rounded-[20px] border border-line bg-surface/60 p-6 sm:p-8">
                  <div className="flex items-center justify-between">
                    <span
                      aria-hidden
                      className="grid size-11 place-items-center rounded-[12px] bg-volta/10 text-volta-ink"
                    >
                      <Icon size={20} />
                    </span>
                    <span aria-hidden className="font-mono text-[13px] text-mute">
                      {String(index + 1).padStart(2, '0')}
                    </span>
                  </div>
                  <h3 className="mt-6 text-[18px] font-medium tracking-[-0.01em] text-ink">{step.title}</h3>
                  <p className="mt-2 text-[14px] leading-relaxed text-ink-2">{step.body}</p>
                </div>
              </Reveal>
            </li>
          )
        })}
      </ol>
    </Section>
  )
}

function MaintainSection() {
  const t = installersContent
  return (
    <Section className="grid gap-12 border-t border-line lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)] lg:gap-16">
      <Reveal>
        <SectionHeading eyebrow={t.maintain.eyebrow} title={t.maintain.title} body={t.maintain.body} />
      </Reveal>
      <ul className="grid gap-3 sm:grid-cols-2">
        {t.maintain.features.map((feature, index) => {
          const Icon = FEATURE_ICONS[feature.key]
          return (
            <li key={feature.key} className={cn(index === t.maintain.features.length - 1 && 'sm:col-span-2')}>
              <Reveal delay={index * 0.05} className="h-full">
                <div className="flex h-full gap-4 rounded-[18px] border border-line bg-surface/60 p-5">
                  <span
                    aria-hidden
                    className="grid size-10 shrink-0 place-items-center rounded-[12px] bg-volta/10 text-volta-ink"
                  >
                    <Icon size={20} />
                  </span>
                  <div className="min-w-0">
                    <h3 className="text-[15px] font-medium text-ink">{feature.title}</h3>
                    <p className="mt-1 text-[13px] leading-relaxed text-ink-2">{feature.body}</p>
                  </div>
                </div>
              </Reveal>
            </li>
          )
        })}
      </ul>
    </Section>
  )
}

function ComingSoonSection() {
  const t = installersContent
  return (
    <section className="mx-auto max-w-[1440px] px-4 sm:px-8 lg:px-12">
      <Reveal>
        <div className="relative overflow-hidden rounded-[24px] border border-dashed border-line-strong p-6 sm:p-10">
          <div
            aria-hidden
            className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_100%_0%,rgba(255,199,44,0.10),transparent_55%)]"
          />
          <div className="relative flex flex-col gap-5 sm:flex-row sm:items-center sm:justify-between">
            <div className="max-w-[640px]">
              <span className="inline-flex items-center rounded-full border border-solar/40 bg-solar/10 px-3 py-1 text-[12px] font-medium text-accent-ink">
                {t.comingSoon.badge}
              </span>
              <h2 className="mt-4 font-display text-[26px] leading-tight font-semibold tracking-[-0.02em] text-ink sm:text-[32px]">
                {t.comingSoon.title}
              </h2>
              <p className="mt-3 text-[15px] leading-relaxed text-ink-2">{t.comingSoon.body}</p>
            </div>
            <span
              aria-hidden
              className="hidden size-16 shrink-0 place-items-center rounded-[18px] bg-volta/10 text-volta-ink sm:grid"
            >
              <GridIcon size={28} />
            </span>
          </div>
        </div>
      </Reveal>
    </section>
  )
}

function PartnerSection() {
  const t = installersContent
  return (
    <Section className="grid gap-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)] lg:gap-14">
      <Reveal>
        <SectionHeading
          eyebrow={t.partnerEnquiry.eyebrow}
          title={t.partnerEnquiry.title}
          body={t.partnerEnquiry.body}
        />
      </Reveal>

      <div className="lg:sticky lg:top-24 lg:self-start">
        <div
          id={INSTALLERS_FORM_ID}
          className="relative scroll-mt-24 rounded-[22px] border border-line bg-surface [background-image:var(--t-card-bg)] p-5 shadow-card sm:p-8"
        >
          <ContactForm id="partner-contact-form" />
        </div>
      </div>
    </Section>
  )
}
