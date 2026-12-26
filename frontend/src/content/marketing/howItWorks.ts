/**
 * Copy for the public "How it works" page (/how-it-works).
 * Every fact comes from docs/design/volta-ui-design-brief.md (Parts B, C, F, H) or src/content/landing.ts,
 * except several homes per account, which is live in the app (the brief still lists it as coming soon).
 * Sample figures (Part H) appear only inside mock-ups labelled "Illustrative".
 */

export type Cta = { label: string; href: string }

export type ReviewRow = {
  key: 'panels' | 'inverter' | 'battery' | 'tariff'
  label: string
  /** Sample summary line. */
  detail: string
}

export type OnboardingStep = {
  key: 'panels' | 'inverter' | 'battery' | 'grid' | 'appliances' | 'review'
  title: string
  /** Shown when the step only appears for some system types. */
  onlyFor?: string
  fields: readonly string[]
  note?: string
}

export type Step = {
  step: '01' | '02' | '03'
  title: string
  duration?: string
  body: string
  points: readonly string[]
}

export type DailyKey = 'watch' | 'explain' | 'predict' | 'save' | 'act' | 'alert' | 'report'

export type DailyItem = {
  key: DailyKey
  verb: string
  title: string
  body: string
  /** Where the full story lives. Each destination is linked at most once on the page. */
  link?: Cta
}

export type FreshnessState = 'live' | 'stale' | 'offline'

export type Freshness = {
  state: FreshnessState
  badge: string
  title: string
  body: string
}

export type SystemTypeKey = 'on-grid' | 'off-grid' | 'hybrid'

export type SystemType = {
  key: SystemTypeKey
  name: string
  body: string
  asks: { battery: boolean; grid: boolean }
}

type HowItWorksCopy = {
  hero: {
    eyebrow: string
    titleLead: string
    titleAccent: string
    body: string
    primary: Cta
  }
  /** Hero mock-up: the onboarding "Review & finish" summary card, filled with Part H sample data. */
  reviewMock: {
    label: string
    illustrative: string
    rows: readonly ReviewRow[]
    appliancesLabel: string
    appliances: readonly { name: string; critical: boolean }[]
    criticalLabel: string
    editLabel: string
    cta: string
  }
  stepsSection: { eyebrow: string; title: string; body: string; onboardingLabel: string }
  /** Brief C1: the onboarding wizard steps. */
  onboardingSteps: readonly OnboardingStep[]
  /** Landing HOW_IT_WORKS, expanded with what actually happens (brief C1, C2, D4, FAQ). */
  steps: readonly Step[]
  dailySection: {
    eyebrow: string
    title: string
    body: string
    soonLabel: string
    soon: readonly string[]
  }
  /** Brief C2–C9. */
  daily: readonly DailyItem[]
  honestySection: {
    eyebrow: string
    title: string
    body: string
    footnote: string
    checksTitle: string
    checks: readonly string[]
  }
  /** Brief C2 badges, with the Part F microcopy. */
  freshness: readonly Freshness[]
  systemsSection: {
    eyebrow: string
    title: string
    body: string
    batteryLabel: string
    gridLabel: string
    askedLabel: string
    skippedLabel: string
  }
  systemTypes: readonly SystemType[]
  /** Several homes in one account (live in the app). */
  homesSection: {
    eyebrow: string
    title: string
    body: string
    points: readonly string[]
  }
  /** Illustrative mock of the top-bar home switcher. */
  homesMock: {
    label: string
    homes: readonly { name: string; detail: string; primary: boolean }[]
    primaryLabel: string
    addLabel: string
  }
}

export const howItWorksContent: HowItWorksCopy = {
  hero: {
    eyebrow: 'How it works',
    titleLead: 'Set up your sun in',
    titleAccent: '3 minutes.',
    body: 'Connect your system, tell Volta about your home, and get answers, savings and safe automation. Volta watches your panels, battery and grid, explains it in plain language, and never touches a switch you didn’t approve.',
    primary: { label: 'Get started', href: '/register' },
  },
  reviewMock: {
    label: 'Review & finish',
    illustrative: 'Illustrative',
    rows: [
      { key: 'panels', label: 'Your solar panels', detail: '12 × Monocrystalline · Pune' },
      { key: 'inverter', label: 'Your inverter', detail: 'Growatt · 5 kW Hybrid' },
      { key: 'battery', label: 'Battery & backup', detail: '10 kWh · reserve 20%' },
      { key: 'tariff', label: 'Grid & tariff', detail: '₹8.50/unit · ToD peak 18:00 to 22:00' },
    ],
    appliancesLabel: 'Your appliances',
    appliances: [
      { name: 'Geyser', critical: false },
      { name: 'Washer', critical: false },
      { name: 'Pump', critical: false },
      { name: 'EV charger', critical: false },
      { name: 'Fridge', critical: true },
    ],
    criticalLabel: 'Critical, never auto-off',
    editLabel: 'Edit',
    cta: 'Start monitoring',
  },
  stepsSection: {
    eyebrow: 'Three steps',
    title: 'From rooftop to real answers.',
    body: 'A friendly wizard learns your system. Steps adapt to your system type, so nobody answers irrelevant questions.',
    onboardingLabel: 'What the setup asks',
  },
  onboardingSteps: [
    {
      key: 'panels',
      title: 'Your solar panels',
      fields: [
        'Panel type',
        'Number of panels',
        'System type',
        'Location',
        'Average monthly bill (optional)',
      ],
    },
    { key: 'inverter', title: 'Your inverter', fields: ['Brand', 'System capacity in kW'] },
    {
      key: 'battery',
      title: 'Battery & backup',
      onlyFor: 'Off-grid and Hybrid only',
      fields: ['Battery capacity in kWh', 'Backup needed: ~2 h, ~4 h, 8 h+', 'Minimum reserve 5 to 50%'],
      note: 'Never discharge below this.',
    },
    {
      key: 'grid',
      title: 'Grid & tariff',
      onlyFor: 'On-grid and Hybrid only',
      fields: ['Meter type', 'Sanctioned load', 'Tariff type', 'Utility / DISCOM'],
    },
    {
      key: 'appliances',
      title: 'Your appliances',
      fields: ['Washing machine', 'Water heater / geyser', 'EV charger', 'Water pump', 'AC', 'Refrigerator'],
      note: 'Mark any as “Critical, never auto-off” with a lock toggle.',
    },
    {
      key: 'review',
      title: 'Review & finish',
      fields: ['Summary card', 'Edit links per section'],
      note: 'Then tap “Start monitoring”.',
    },
  ],
  steps: [
    {
      step: '01',
      title: 'Connect your system',
      body: 'Link your inverter, battery and meter. Volta starts reading within minutes.',
      points: [
        'During setup we check your inverter model and tell you exactly what we can read.',
        'Volta reads your panels, inverter, battery and meter every few seconds.',
        'Every screen shows how fresh the data is.',
      ],
    },
    {
      step: '02',
      title: 'Tell Volta about your home',
      duration: '3 min',
      body: 'A 3-minute setup: panels, battery, tariff and the appliances that must never switch off.',
      points: [],
    },
    {
      step: '03',
      title: 'Get answers, savings and safe automation',
      body: 'Live picture, plain answers, forecasts and rules that only run when you say so.',
      points: [
        'A live picture of where every watt comes from and goes to: sun, battery, grid, home.',
        'Plain answers from Suryaa, with real numbers from your own system.',
        'Automation you approve, preview, test on last week’s data and stop with one kill switch.',
      ],
    },
  ],
  dailySection: {
    eyebrow: 'Every day',
    title: 'What Volta does every day.',
    body: 'Once you are set up, Volta works in a steady loop: watch, explain, predict, save, act only with permission, alert and report.',
    soonLabel: 'Coming soon',
    soon: ['Replies in Hindi, Marathi and Hinglish', 'Voice', 'WhatsApp assistant'],
  },
  daily: [
    {
      key: 'watch',
      verb: 'Watch',
      title: 'Your home, right now.',
      body: 'Sun, battery, grid and home on one animated picture, updated every few seconds, with a human-readable activity log.',
    },
    {
      key: 'explain',
      verb: 'Explain',
      title: 'Plain answers with real numbers.',
      body: 'Ask Suryaa anything about your energy. Every answer shows what it saw, why it matters, what to do and what it’s worth, and “Show the numbers” reveals the facts used.',
      link: { label: 'Meet Suryaa', href: '/suryaa' },
    },
    {
      key: 'predict',
      verb: 'Predict',
      title: 'Know tomorrow’s sun today.',
      body: '24-hour solar forecast with a confidence band, a battery plan for the day, and backup hours if the grid fails.',
    },
    {
      key: 'save',
      verb: 'Find savings',
      title: 'Savings you can see.',
      body: 'Best times to run heavy appliances, bill checks against your meter, and what-if upgrades with payback. Each tip can be accepted, dismissed or saved for later.',
    },
    {
      key: 'act',
      verb: 'Act with permission',
      title: 'Smart, but on your terms.',
      body: 'Rules in plain words become WHEN / IF / THEN / LIMITS blocks, pass safety and conflict checks, dry-run on last week, and run only after you approve. You choose the level: Manual, Suggest, Assisted or Auto within rules.',
      link: { label: 'Safety & privacy', href: '/safety' },
    },
    {
      key: 'alert',
      verb: 'Alert',
      title: 'Problems caught before they cost you.',
      body: 'Under-performing panels, inverter faults and quiet sensors, explained and marked high, medium or low. In an outage, essential loads are protected first.',
    },
    {
      key: 'report',
      verb: 'Report',
      title: 'A weekly report, written from your numbers.',
      body: 'Weekly and monthly reports with generation, savings, best and worst day, what changed and one recommendation. In-app and by email.',
    },
  ],
  honestySection: {
    eyebrow: 'Honest about data',
    title: 'If data is old, Volta says so.',
    body: 'Every figure comes from your system and is calculated, not made up by AI. When data is old or missing, Volta tells you instead of pretending.',
    footnote:
      'If the internet goes down, your solar system keeps working as normal. Volta catches up when the connection returns.',
    checksTitle: 'Checked continuously',
    checks: [
      'Energy balance: sun + grid + battery = home load.',
      'Each sensor shown as online, stale or offline, with its last-seen time.',
    ],
  },
  freshness: [
    {
      state: 'live',
      badge: 'Live · updated 4 s ago',
      title: 'Live',
      body: 'Fresh readings from your system. Answers use the latest numbers.',
    },
    {
      state: 'stale',
      badge: 'Data 12 min old',
      title: 'Old data',
      body: 'Data is 12 min old, so answers may be less precise.',
    },
    {
      state: 'offline',
      badge: 'Offline',
      title: 'Offline',
      body: 'Can’t reach your inverter. Showing last known data from 09:14.',
    },
  ],
  systemsSection: {
    eyebrow: 'System types',
    title: 'Works for every system type.',
    body: 'Pick On-grid, Off-grid or Hybrid in the first step. The rest of the setup adapts, so you only answer what applies to you.',
    batteryLabel: 'Battery & backup',
    gridLabel: 'Grid & tariff',
    askedLabel: 'Asked',
    skippedLabel: 'Skipped',
  },
  systemTypes: [
    {
      key: 'on-grid',
      name: 'On-grid',
      body: 'Connected to the grid without a battery. Live monitoring, answers, forecasts, bill checks and appliance timing. Backup features appear when a battery is present.',
      asks: { battery: false, grid: true },
    },
    {
      key: 'off-grid',
      name: 'Off-grid',
      body: 'Runs on your panels and battery alone. Setup asks about battery capacity, the backup you need and the reserve Volta must never cross.',
      asks: { battery: true, grid: false },
    },
    {
      key: 'hybrid',
      name: 'Hybrid',
      body: 'Hybrid systems use a battery for backup and stay connected to the grid; the setup asks about both.',
      asks: { battery: true, grid: true },
    },
  ],
  homesSection: {
    eyebrow: 'Several homes',
    title: 'Several homes, one account.',
    body: 'Look after your own home and, say, your parents’ home from the same account. Switch between them from the top bar.',
    points: [
      'Each home keeps its own system, tariff, appliances and rules.',
      'Add another home whenever you need to. It gets its own setup.',
      'Choose one as your primary home.',
    ],
  },
  homesMock: {
    label: 'Your homes',
    homes: [
      { name: 'My home', detail: 'Pune · 5 kW Hybrid', primary: true },
      { name: 'Parents’ home', detail: 'Delhi', primary: false },
    ],
    primaryLabel: 'Primary',
    addLabel: 'Add another home',
  },
}
