/**
 * Pricing page content: plans, prices and the feature matrix.
 *
 * This file is the single source of truth for what each plan includes and costs.
 * The data model (plan ids, prices, links, the feature matrix) is kept apart from the display copy in
 * `pricingContent`.
 *
 * Prices are not decided yet. To publish them, fill in `price` on a plan
 * (whole rupees, INR). While a value is `null` the page shows "Pricing coming soon",
 * and the monthly/yearly toggle only appears once a paid plan has a real price.
 */

/** Plan ids match the backend subscription tiers. */
export const PLAN_IDS = ['free', 'plus', 'pro'] as const
export type PlanId = (typeof PLAN_IDS)[number]

export const BILLING_PERIODS = ['monthly', 'yearly'] as const
export type BillingPeriod = (typeof BILLING_PERIODS)[number]

/** Prices are formatted as ₹ in the Indian number system. */
export const CURRENCY = { code: 'INR', locale: 'en-IN' } as const

/** Amount in whole rupees per billing period; `null` = not announced yet. */
export type PlanPrice = Record<BillingPeriod, number | null>

export type Plan = {
  id: PlanId
  name: string
  price: PlanPrice
  ctaHref: string
  /** Visual accent only (Sunrise border). Not a popularity claim. */
  accent?: boolean
}

export const PLANS: readonly Plan[] = [
  { id: 'free', name: 'Free', price: { monthly: 0, yearly: 0 }, ctaHref: '/register' },
  {
    id: 'plus',
    name: 'Plus',
    price: { monthly: null, yearly: null },
    ctaHref: '/register',
  },
  {
    id: 'pro',
    name: 'Pro',
    price: { monthly: null, yearly: null },
    ctaHref: '/register',
    accent: true,
  },
]

/** Product principle: these are never behind a paywall. */
export const EVERY_PLAN_ITEM_IDS = ['safety', 'critical', 'reserve', 'kill', 'privacy', 'data'] as const
export type EveryPlanItemId = (typeof EVERY_PLAN_ITEM_IDS)[number]

/** Relative "questions per day" allowance shown in the comparison table. */
export type QuotaLevel = 'limited' | 'more' | 'highest'

/**
 * A comparison cell:
 * - `true` / `false`: included / not included
 * - `{ quota }`: a short relative value such as "Limited"
 * - `'soon'`: on the roadmap, shown with a "Coming soon" badge
 */
export type FeatureCell = boolean | { quota: QuotaLevel } | 'soon'

export type FeatureGroupId =
  'monitoring' | 'suryaa' | 'insights' | 'automation' | 'household' | 'safety' | 'soon'

export type FeatureRowId =
  | 'onboarding'
  | 'liveFlow'
  | 'freshness'
  | 'activityLog'
  | 'alerts'
  | 'outage'
  | 'askSuryaa'
  | 'questionsPerDay'
  | 'deviceActions'
  | 'documents'
  | 'forecast'
  | 'bestTime'
  | 'recommendations'
  | 'billCheck'
  | 'tariffs'
  | 'whatIf'
  | 'reports'
  | 'rules'
  | 'ruleChecks'
  | 'dryRun'
  | 'familyAccess'
  | 'installerAccess'
  | 'safetyLayer'
  | 'criticalLocked'
  | 'reserveProtected'
  | 'killSwitch'
  | 'privacyControls'
  | 'dataRights'
  | 'whatsapp'
  | 'languages'
  | 'households'

export type FeatureRow = { id: FeatureRowId; soon?: boolean; values: Record<PlanId, FeatureCell> }

export type FeatureGroup = { id: FeatureGroupId; rows: readonly FeatureRow[] }

/** Included from `plan` upwards. */
const from = (plan: PlanId): Record<PlanId, FeatureCell> => {
  const start = PLAN_IDS.indexOf(plan)
  return { free: start <= 0, plus: start <= 1, pro: start <= 2 }
}

const ALL = from('free')
const SOON_IN_PRO: Record<PlanId, FeatureCell> = { free: false, plus: false, pro: 'soon' }

export const FEATURE_GROUPS: readonly FeatureGroup[] = [
  {
    id: 'monitoring',
    rows: [
      { id: 'onboarding', values: ALL },
      { id: 'liveFlow', values: ALL },
      { id: 'freshness', values: ALL },
      { id: 'activityLog', values: ALL },
      { id: 'alerts', values: ALL },
      { id: 'outage', values: ALL },
    ],
  },
  {
    id: 'suryaa',
    rows: [
      { id: 'askSuryaa', values: ALL },
      {
        id: 'questionsPerDay',
        values: { free: { quota: 'limited' }, plus: { quota: 'more' }, pro: { quota: 'highest' } },
      },
      { id: 'deviceActions', values: from('pro') },
      { id: 'documents', values: from('pro') },
    ],
  },
  {
    id: 'insights',
    rows: [
      { id: 'forecast', values: from('plus') },
      { id: 'bestTime', values: from('plus') },
      { id: 'recommendations', values: from('plus') },
      { id: 'billCheck', values: from('plus') },
      { id: 'tariffs', values: from('plus') },
      { id: 'whatIf', values: from('plus') },
      { id: 'reports', values: from('plus') },
    ],
  },
  {
    id: 'automation',
    rows: [
      { id: 'rules', values: from('pro') },
      { id: 'ruleChecks', values: from('pro') },
      { id: 'dryRun', values: from('pro') },
    ],
  },
  {
    id: 'household',
    rows: [
      { id: 'familyAccess', values: from('pro') },
      { id: 'installerAccess', values: from('pro') },
      { id: 'households', values: from('pro') },
    ],
  },
  {
    id: 'safety',
    rows: [
      { id: 'safetyLayer', values: ALL },
      { id: 'criticalLocked', values: ALL },
      { id: 'reserveProtected', values: ALL },
      { id: 'killSwitch', values: ALL },
      { id: 'privacyControls', values: ALL },
      { id: 'dataRights', values: ALL },
    ],
  },
  {
    id: 'soon',
    rows: [
      { id: 'whatsapp', soon: true, values: SOON_IN_PRO },
      { id: 'languages', soon: true, values: SOON_IN_PRO },
    ],
  },
]

export type PlanCopy = {
  /** One line on who the plan is for. */
  tagline: string
  /** Lead-in shown above the highlights, e.g. "Everything in Free, plus". */
  includesPrevious?: string
  /** Top features shown on the plan card (5-6). */
  highlights: string[]
  ctaLabel: string
}

export type FeatureRowCopy = { name: string; detail?: string }

export type PricingFaqItem = { q: string; a: string }

type PricingCopy = {
  hero: { eyebrow: string; title: string; body: string }
  plans: Record<PlanId, PlanCopy>
  price: {
    /** Shown next to a ₹0 price. */
    free: string
    comingSoon: string
    perPeriod: Record<BillingPeriod, string>
    periodLabel: Record<BillingPeriod, string>
    toggleLabel: string
    plansLabel: string
    /** Screen-reader context appended to the card links; `{plan}` is replaced by the plan name. */
    ctaContext: string
  }
  everyPlan: {
    eyebrow: string
    title: string
    body: string
    items: { id: EveryPlanItemId; title: string; body: string }[]
  }
  /** One line under the plan cards: the page's only "talk to us" link, plus the jump to the table. */
  plansFooter: {
    question: string
    contactLink: { label: string; href: string }
  }
  comparison: {
    eyebrow: string
    title: string
    jumpLink: string
    caption: string
    featureHeader: string
    included: string
    notIncluded: string
    soonBadge: string
    scrollHint: string
    quota: Record<QuotaLevel, string>
    groups: Record<FeatureGroupId, string>
    rows: Record<FeatureRowId, FeatureRowCopy>
  }
  faq: {
    eyebrow: string
    title: string
    items: PricingFaqItem[]
  }
}

export const pricingContent: PricingCopy = {
  hero: {
    eyebrow: 'Pricing',
    title: 'Simple plans for every solar home.',
    body: 'Start free and add planning, bill tools and automation when you need them. Every plan includes the full safety layer and your privacy controls.',
  },
  plans: {
    free: {
      tagline: 'See what your solar system is doing, live, with nothing to pay.',
      highlights: [
        'Guided onboarding',
        'Live energy flow and snapshot tiles',
        'Alerts and system health',
        'Outage and backup view',
        'Activity log and data freshness badge',
        'Ask Suryaa, limited questions per day',
      ],
      ctaLabel: 'Get started',
    },
    plus: {
      tagline: 'Plan your day around the sun and keep your electricity bill in check.',
      includesPrevious: 'Everything in Free, plus',
      highlights: [
        'Solar forecast and battery plan',
        'Best time to run appliances',
        'Recommendations for your home',
        'Bill upload and bill check',
        'Tariff management and What-if simulator',
        'Weekly and monthly reports by email',
      ],
      ctaLabel: 'Get started',
    },
    pro: {
      tagline: 'Let Volta act for you, safely, and bring your family and installer in.',
      includesPrevious: 'Everything in Plus, plus',
      highlights: [
        'Automation rules with safety and conflict checks',
        '7-day dry run before a rule goes live',
        'Device actions from chat, with your confirmation',
        'My Documents with cited answers',
        'Family member and installer access',
        'Several homes in one account',
      ],
      ctaLabel: 'Get started',
    },
  },
  price: {
    free: 'Free',
    comingSoon: 'Pricing coming soon',
    perPeriod: { monthly: '/ month', yearly: '/ year' },
    periodLabel: { monthly: 'Monthly', yearly: 'Yearly' },
    toggleLabel: 'Billing period',
    plansLabel: 'Plans',
    ctaContext: 'with {plan}',
  },
  plansFooter: {
    question: 'Questions about plans?',
    contactLink: { label: 'Talk to us', href: '/contact' },
  },
  everyPlan: {
    eyebrow: 'Included in every plan',
    title: 'Safety and privacy are not upgrades.',
    body: 'The protections that keep your home running and your data yours come with Free, Plus and Pro alike.',
    items: [
      { id: 'safety', title: 'Safety layer', body: 'Every action is checked before it runs.' },
      {
        id: 'critical',
        title: 'Critical appliances locked',
        body: 'The fridge and anything you mark critical are never switched off automatically.',
      },
      { id: 'reserve', title: 'Battery reserve protected', body: 'Your backup reserve is never crossed.' },
      { id: 'kill', title: 'Kill switch', body: 'Stop all automation instantly, from any screen.' },
      { id: 'privacy', title: 'Privacy controls', body: 'You decide who sees what, including installers.' },
      {
        id: 'data',
        title: 'Download or delete your data',
        body: 'Take a copy or erase everything, any time.',
      },
    ],
  },
  comparison: {
    eyebrow: 'Compare plans',
    title: 'Everything, side by side.',
    jumpLink: 'Compare all features',
    caption: 'Features included in the Free, Plus and Pro plans',
    featureHeader: 'Feature',
    included: 'Included',
    notIncluded: 'Not included',
    soonBadge: 'Coming soon',
    scrollHint: 'Swipe sideways to see all plans.',
    quota: { limited: 'Limited', more: 'More', highest: 'Highest' },
    groups: {
      monitoring: 'Monitoring',
      suryaa: 'Ask Suryaa',
      insights: 'Insights & bills',
      automation: 'Automation',
      household: 'Household & access',
      safety: 'Safety & privacy',
      soon: 'Coming soon',
    },
    rows: {
      onboarding: { name: 'Guided onboarding' },
      liveFlow: { name: 'Live energy flow and snapshot tiles' },
      freshness: { name: 'Data freshness badge' },
      activityLog: { name: 'Activity log' },
      alerts: { name: 'Alerts and system health' },
      outage: { name: 'Outage and backup view' },
      askSuryaa: { name: 'Ask Suryaa about your system' },
      questionsPerDay: { name: 'Questions per day' },
      deviceActions: { name: 'Device actions from chat', detail: 'Nothing runs until you confirm.' },
      documents: { name: 'My Documents with cited answers' },
      forecast: { name: 'Solar forecast and battery plan' },
      bestTime: { name: 'Best time to run appliances' },
      recommendations: { name: 'Recommendations' },
      billCheck: { name: 'Bill upload and bill check' },
      tariffs: { name: 'Tariff management' },
      whatIf: { name: 'What-if simulator' },
      reports: { name: 'Weekly and monthly reports by email' },
      rules: { name: 'Automation rules' },
      ruleChecks: { name: 'Safety check and conflict check on every rule' },
      dryRun: { name: '7-day dry run before a rule goes live' },
      familyAccess: { name: 'Family member access' },
      installerAccess: {
        name: 'Installer access',
        detail: 'Installers see system health, never your private data.',
      },
      safetyLayer: { name: 'Safety layer' },
      criticalLocked: { name: 'Critical appliances locked' },
      reserveProtected: { name: 'Battery reserve protected' },
      killSwitch: { name: 'Kill switch' },
      privacyControls: { name: 'Privacy controls' },
      dataRights: { name: 'Download or delete your data' },
      whatsapp: { name: 'WhatsApp assistant' },
      languages: { name: 'Suryaa replies in Hindi, Marathi and Hinglish, plus voice' },
      households: {
        name: 'Multiple households',
        detail:
          'Switch homes from the top bar. Each home keeps its own system, tariff, appliances and rules.',
      },
    },
  },
  faq: {
    eyebrow: 'Pricing FAQ',
    title: 'Questions about plans.',
    items: [
      {
        q: 'Is the safety layer a paid feature?',
        a: 'No. The safety layer, locked critical appliances, the protected battery reserve, the kill switch and your privacy controls are part of every plan, including Free.',
      },
      {
        q: 'Can I start for free?',
        a: 'Yes. Create an account and you start on Free, with live monitoring, alerts, the outage view and Ask Suryaa.',
      },
      {
        q: 'When will prices for Plus and Pro be announced?',
        a: 'We are finalising them now. If you would like to hear first or talk through which plan suits your home, get in touch through the contact page.',
      },
      {
        q: 'What is the difference between Plus and Pro?',
        a: 'Plus helps you plan: solar forecast, battery plan, best times to run appliances, bill check, tariffs and reports. Pro adds automation rules with a 7-day dry run, device actions from chat, My Documents, access for family and your installer, and several homes in one account.',
      },
      {
        q: 'Can I manage more than one home?',
        a: 'Yes, on Pro. Add another home, switch between homes from the top bar and set a primary home. Each home keeps its own system, tariff, appliances and rules.',
      },
      {
        q: 'How many questions can I ask Suryaa?',
        a: 'Every plan includes Ask Suryaa. Free has a limited number of questions per day, Plus gives you more, and Pro has the highest limits.',
      },
      {
        q: 'Can I download or delete my data on the Free plan?',
        a: 'Yes. Downloading or deleting your data is available on every plan.',
      },
      {
        q: 'Are WhatsApp, Suryaa replies in Hindi or Marathi, and voice support included?',
        a: 'Not yet. They are on our roadmap and marked as coming soon. They are not available on any plan today.',
      },
    ],
  },
}
