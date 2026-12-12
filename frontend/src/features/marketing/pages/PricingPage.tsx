import { useId, useState, type ComponentType } from 'react'
import { Link } from 'react-router'
import { ButtonLink } from '@/components/ui/Button'
import {
  ArrowRightIcon,
  BatteryIcon,
  CheckIcon,
  DownloadIcon,
  EyeIcon,
  LockIcon,
  PlusIcon,
  PowerIcon,
  ShieldIcon,
} from '@/components/ui/icons'
import {
  BILLING_PERIODS,
  CURRENCY,
  FEATURE_GROUPS,
  PLANS,
  pricingContent,
  type BillingPeriod,
  type EveryPlanItemId,
  type FeatureCell,
  type Plan,
} from '@/content/pricing'
import { Section, SectionHeading } from '@/features/landing/sections/SectionHeading'
import { cn } from '@/lib/cn'
import { MarketingLayout } from '../MarketingLayout'
import { PageHero } from '../PageHero'

type IconType = ComponentType<{ size?: number; className?: string }>

const COMPARE_ID = 'compare'

const EVERY_PLAN_ICONS: Record<EveryPlanItemId, IconType> = {
  safety: ShieldIcon,
  critical: LockIcon,
  reserve: BatteryIcon,
  kill: PowerIcon,
  privacy: EyeIcon,
  data: DownloadIcon,
}

const priceFormatter = new Intl.NumberFormat(CURRENCY.locale, {
  style: 'currency',
  currency: CURRENCY.code,
  maximumFractionDigits: 0,
})

const isPaid = (plan: Plan) => plan.id !== 'free'

/** Fills the `{plan}` placeholder in a screen-reader context string. */
const withPlan = (template: string, plan: Plan) => template.replace('{plan}', plan.name)

/** Periods for which at least one paid plan has a published price. */
const PRICED_PERIODS: readonly BillingPeriod[] = BILLING_PERIODS.filter((period) =>
  PLANS.some((plan) => isPaid(plan) && plan.price[period] !== null),
)

export default function PricingPage() {
  const [period, setPeriod] = useState<BillingPeriod>(PRICED_PERIODS[0] ?? 'monthly')
  const showToggle = PRICED_PERIODS.length > 0
  const t = pricingContent

  return (
    <MarketingLayout cta={false} title="Pricing">
      <PageHero eyebrow={t.hero.eyebrow} title={t.hero.title} body={<p>{t.hero.body}</p>} />

      <section
        aria-label={t.price.plansLabel}
        className="relative mx-auto max-w-[1440px] px-4 pb-20 sm:px-8 lg:px-12 lg:pb-28"
      >
        {showToggle && <PeriodToggle value={period} onChange={setPeriod} />}
        <ul className="grid gap-5 lg:grid-cols-3">
          {PLANS.map((plan) => (
            <li key={plan.id} className="flex">
              <PlanCard plan={plan} period={period} />
            </li>
          ))}
        </ul>
        <div className="mt-8 flex flex-col items-center gap-3 text-center text-[14px] sm:flex-row sm:justify-center sm:gap-6">
          <a
            href={`#${COMPARE_ID}`}
            className="inline-flex items-center gap-1.5 font-medium text-accent-ink hover:underline"
          >
            {t.comparison.jumpLink} <ArrowRightIcon size={14} />
          </a>
          <span aria-hidden className="hidden h-4 w-px bg-line sm:block" />
          <p className="text-ink-2">
            {t.plansFooter.question}{' '}
            <Link to={t.plansFooter.contactLink.href} className="font-medium text-accent-ink hover:underline">
              {t.plansFooter.contactLink.label}
            </Link>
          </p>
        </div>
      </section>

      <EveryPlanStrip />
      <ComparisonTable />
      <PricingFaq />
    </MarketingLayout>
  )
}

function PeriodToggle({
  value,
  onChange,
}: {
  value: BillingPeriod
  onChange: (period: BillingPeriod) => void
}) {
  const t = pricingContent
  return (
    <div className="mb-8 flex justify-center">
      <div
        role="group"
        aria-label={t.price.toggleLabel}
        className="inline-flex rounded-full border border-line bg-surface/60 p-1"
      >
        {BILLING_PERIODS.map((option) => (
          <button
            key={option}
            type="button"
            aria-pressed={value === option}
            onClick={() => onChange(option)}
            className={cn(
              'h-9 rounded-full px-5 text-[13px] font-medium transition-colors',
              value === option ? 'bg-ink text-bg' : 'text-ink-2 hover:text-ink',
            )}
          >
            {t.price.periodLabel[option]}
          </button>
        ))}
      </div>
    </div>
  )
}

function PlanPriceDisplay({ plan, period }: { plan: Plan; period: BillingPeriod }) {
  const t = pricingContent
  const amount = plan.price[period]

  if (amount === null) {
    return (
      <p className="font-display text-[22px] leading-tight font-semibold text-ink">{t.price.comingSoon}</p>
    )
  }

  return (
    <p className="flex items-baseline gap-2">
      <span className="font-display text-[40px] leading-none font-semibold tracking-[-0.03em] text-ink tabular">
        {priceFormatter.format(amount)}
      </span>
      <span className="text-[14px] text-mute">{amount === 0 ? t.price.free : t.price.perPeriod[period]}</span>
    </p>
  )
}

function PlanCard({ plan, period }: { plan: Plan; period: BillingPeriod }) {
  const headingId = useId()
  const t = pricingContent
  const copy = t.plans[plan.id]

  return (
    <div
      className={cn(
        'flex w-full rounded-[22px] p-px',
        plan.accent ? 'bg-sunrise shadow-[0_12px_48px_rgba(255,106,19,0.18)]' : 'bg-line',
      )}
    >
      <article
        aria-labelledby={headingId}
        className="flex w-full flex-col rounded-[21px] bg-bg bg-[image:var(--t-card-bg)] p-6 sm:p-8"
      >
        <h2
          id={headingId}
          className="font-display text-[26px] leading-tight font-semibold tracking-[-0.02em] text-ink"
        >
          {plan.name}
        </h2>
        <p className="mt-2 min-h-[3em] text-[15px] leading-relaxed text-ink-2">{copy.tagline}</p>

        <div className="mt-6 flex min-h-12 items-end">
          <PlanPriceDisplay plan={plan} period={period} />
        </div>

        <ButtonLink
          href={plan.ctaHref}
          variant="secondary"
          className="mt-6 w-full"
          icon={<ArrowRightIcon size={16} />}
        >
          {copy.ctaLabel}
          <span className="sr-only"> {withPlan(t.price.ctaContext, plan)}</span>
        </ButtonLink>

        <div className="mt-7 border-t border-line pt-6">
          {copy.includesPrevious && (
            <p className="mb-4 text-[13px] font-medium text-ink">{copy.includesPrevious}:</p>
          )}
          <ul className="space-y-3 text-[14px] leading-snug text-ink-2">
            {copy.highlights.map((item) => (
              <li key={item} className="flex gap-2.5">
                <CheckIcon size={16} className="mt-px shrink-0 text-success-ink" />
                {item}
              </li>
            ))}
          </ul>
        </div>
      </article>
    </div>
  )
}

function EveryPlanStrip() {
  const t = pricingContent
  return (
    <div className="border-y border-line bg-surface/40">
      <Section className="grid gap-12 lg:grid-cols-[1fr_1.6fr] lg:gap-20">
        <SectionHeading eyebrow={t.everyPlan.eyebrow} title={t.everyPlan.title} body={t.everyPlan.body} />
        <ul className="grid gap-4 sm:grid-cols-2">
          {t.everyPlan.items.map((item) => {
            const Icon = EVERY_PLAN_ICONS[item.id]
            return (
              <li key={item.id} className="flex gap-4 rounded-[18px] border border-line bg-bg/60 p-5">
                <span className="flex size-10 shrink-0 items-center justify-center rounded-[12px] border border-line text-volta-ink">
                  <Icon size={18} />
                </span>
                <span>
                  <span className="block text-[15px] font-medium text-ink">{item.title}</span>
                  <span className="mt-1 block text-[14px] leading-relaxed text-ink-2">{item.body}</span>
                </span>
              </li>
            )
          })}
        </ul>
      </Section>
    </div>
  )
}

function SoonBadge() {
  const t = pricingContent
  return (
    <span className="inline-flex items-center rounded-full border border-solar/40 bg-solar/10 px-2 py-0.5 font-mono text-[10.5px] tracking-[0.04em] whitespace-nowrap text-accent-ink uppercase">
      {t.comparison.soonBadge}
    </span>
  )
}

function Cell({ value }: { value: FeatureCell }) {
  const t = pricingContent
  if (value === 'soon') return <SoonBadge />
  if (value === true) {
    return (
      <>
        <CheckIcon size={18} className="mx-auto text-success-ink" />
        <span className="sr-only">{t.comparison.included}</span>
      </>
    )
  }
  if (value === false) {
    return (
      <>
        <span aria-hidden className="text-mute">
          –
        </span>
        <span className="sr-only">{t.comparison.notIncluded}</span>
      </>
    )
  }
  return <span className="text-[14px] font-medium text-ink">{t.comparison.quota[value.quota]}</span>
}

function ComparisonTable() {
  const t = pricingContent
  return (
    <Section id={COMPARE_ID} className="scroll-mt-20">
      <SectionHeading eyebrow={t.comparison.eyebrow} title={t.comparison.title} />
      <p className="mt-6 text-[13px] text-mute sm:hidden">{t.comparison.scrollHint}</p>
      <div
        className="relative mt-4 overflow-x-auto rounded-[20px] border border-line sm:mt-12"
        tabIndex={0}
        role="region"
        aria-label={t.comparison.caption}
      >
        <table className="w-full min-w-[600px] border-collapse text-left">
          <caption className="sr-only">{t.comparison.caption}</caption>
          <thead>
            <tr className="border-b border-line">
              <th
                scope="col"
                className="sticky left-0 z-10 w-[46%] bg-bg px-4 py-4 text-[12px] font-medium tracking-[0.06em] text-mute uppercase sm:px-6"
              >
                {t.comparison.featureHeader}
              </th>
              {PLANS.map((plan) => (
                <th
                  key={plan.id}
                  scope="col"
                  className={cn(
                    'bg-bg px-3 py-4 text-center font-display text-[17px] font-semibold text-ink',
                    plan.accent && 'text-sunrise',
                  )}
                >
                  {plan.name}
                </th>
              ))}
            </tr>
          </thead>
          {FEATURE_GROUPS.map((group) => (
            <tbody key={group.id}>
              <tr>
                <th
                  scope="colgroup"
                  colSpan={PLANS.length + 1}
                  className="bg-surface-2/60 px-4 py-3 text-[13px] font-semibold text-ink sm:px-6"
                >
                  <span className="sticky left-4 sm:left-6">{t.comparison.groups[group.id]}</span>
                </th>
              </tr>
              {group.rows.map((row) => {
                const rowCopy = t.comparison.rows[row.id]
                return (
                  <tr key={row.id} className="border-t border-line">
                    <th
                      scope="row"
                      className="sticky left-0 z-10 bg-bg px-4 py-3.5 align-top font-normal sm:px-6"
                    >
                      <span className="flex flex-wrap items-center gap-2 text-[14px] text-ink">
                        {rowCopy.name}
                        {row.soon && <SoonBadge />}
                      </span>
                      {rowCopy.detail && (
                        <span className="mt-1 block text-[12.5px] leading-snug text-mute">
                          {rowCopy.detail}
                        </span>
                      )}
                    </th>
                    {PLANS.map((plan) => (
                      <td key={plan.id} className="px-3 py-3.5 text-center align-middle">
                        <Cell value={row.values[plan.id]} />
                      </td>
                    ))}
                  </tr>
                )
              })}
            </tbody>
          ))}
        </table>
      </div>
    </Section>
  )
}

function PricingFaq() {
  const t = pricingContent
  const [open, setOpen] = useState<number | null>(0)
  const baseId = useId()

  return (
    <div className="border-t border-line">
      <Section className="grid gap-12 lg:grid-cols-[1fr_1.4fr] lg:gap-20">
        <SectionHeading eyebrow={t.faq.eyebrow} title={t.faq.title} />
        <ul className="divide-y divide-line border-y border-line">
          {t.faq.items.map((item, i) => {
            const expanded = open === i
            const panelId = `${baseId}-panel-${i}`
            const buttonId = `${baseId}-button-${i}`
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
                  inert={!expanded}
                  className={cn(
                    'grid transition-[grid-template-rows] duration-300 ease-out-expo',
                    expanded ? 'grid-rows-[1fr]' : 'grid-rows-[0fr]',
                  )}
                >
                  <p className="overflow-hidden pr-10 text-[15px] leading-relaxed text-ink-2">
                    <span className="block pb-6">{item.a}</span>
                  </p>
                </div>
              </li>
            )
          })}
        </ul>
      </Section>
    </div>
  )
}
