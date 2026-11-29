/**
 * Landing page copy (also the shared FinalCta and Footer used by every marketing page).
 */

/* ------------------------------------------------------------------------------------------------ */
/* Pinned story (hero + scroll chapters)                                                             */
/* ------------------------------------------------------------------------------------------------ */

export type CardKind =
  | 'forecast'
  | 'capture'
  | 'twin'
  | 'battery'
  | 'bill'
  | 'suryaa'
  | 'schedule'
  | 'rule'
  | 'alert'
  | 'save'
  | 'report'
  | 'channels'

export type Stop = {
  id: CardKind
  label: string
  headline: string
  body: string
}

type StoryCopy = {
  sectionLabel: string
  chaptersLabel: string
  heroPill: string
  getStarted: string
  watchHowItWorks: string
  scrollCue: string
  stops: Stop[]
}

export const storyContent: StoryCopy = {
  sectionLabel: 'How Volta works',
  chaptersLabel: 'Story chapters',
  heroPill: 'AI energy co-pilot for solar homes',
  getStarted: 'Get started',
  watchHowItWorks: 'Watch how it works',
  scrollCue: 'Scroll to follow one ray of sunlight',
  stops: [
    {
      id: 'forecast',
      label: 'Forecast',
      headline: 'Your sun, fully understood.',
      body: 'Volta watches your panels, battery and grid, explains it in plain language, and saves you money. Only with your say-so.',
    },
    {
      id: 'capture',
      label: 'Capture and sense',
      headline: 'Every ray, counted.',
      body: 'Volta reads your panels, inverter, battery and meter every few seconds, and shows you how fresh the data is.',
    },
    {
      id: 'twin',
      label: 'Digital twin',
      headline: 'A living copy of your home.',
      body: 'Volta builds a digital twin that mirrors every flow, checks that sun plus grid plus battery equals your home load, and flags any sensor that goes quiet.',
    },
    {
      id: 'battery',
      label: 'Store and backup',
      headline: 'Stored for when it matters.',
      body: 'Know exactly how many hours of backup you have, before the grid drops. Your reserve is never crossed.',
    },
    {
      id: 'bill',
      label: 'Documents and bills',
      headline: 'Drop a bill. Volta reads it.',
      body: 'Upload a PDF or a photo. Volta pulls out the key fields, tells you how sure it is, and checks the bill against your meter.',
    },
    {
      id: 'suryaa',
      label: 'Ask Suryaa',
      headline: 'Ask anything. Get the numbers.',
      body: 'Suryaa answers from your own data and your own documents. It explains the numbers and shows where they came from.',
    },
    {
      id: 'schedule',
      label: 'Split and schedule',
      headline: 'See where every watt goes.',
      body: 'The house opens up and each appliance shows the best time to run, and the rupees you save.',
    },
    {
      id: 'rule',
      label: 'Automate safely',
      headline: 'Smart, on your terms.',
      body: 'Describe a rule in plain words. Volta turns it into blocks, checks it for safety and conflicts, tests it on last week, and waits for your approval.',
    },
    {
      id: 'alert',
      label: 'Alert and protect',
      headline: 'Caught before it costs you.',
      body: 'Volta spots a weak panel or a sensor gone quiet, and tells you in plain words. In an outage, it protects your essentials first.',
    },
    {
      id: 'save',
      label: 'Save',
      headline: 'Savings you can see.',
      body: 'Every rupee is traced back to a kilowatt-hour your system actually made, stored or didn’t buy.',
    },
    {
      id: 'report',
      label: 'Report and share',
      headline: 'A weekly report, written from your numbers.',
      body: 'Every week Volta writes up what happened and suggests one thing to try. You decide who sees what.',
    },
    {
      id: 'channels',
      label: 'Manage anywhere',
      headline: 'Let your sun think for you.',
      body: 'Web, mobile and email today. WhatsApp and voice are coming soon.',
    },
  ],
}

/* ------------------------------------------------------------------------------------------------ */
/* Story cards (the glass cards beside each chapter)                                                 */
/* ------------------------------------------------------------------------------------------------ */

export type ConsentKey = 'installer' | 'memory' | 'share'
export type RuleBlockKey = 'when' | 'if' | 'then' | 'limits'
export type Channel = { name: string; live: boolean }

type StoryCardsCopy = {
  forecast: { title: string; place: string; tomorrow: string; battery: string }
  capture: { title: string; live: string; solar: string; home: string; export: string; footnote: string }
  twin: {
    title: string
    balanceTitle: string
    balanceBody: string
    sensors: { name: string; status: string; ok: boolean }[]
  }
  battery: { title: string; duration: string; footnote: string }
  bill: {
    status: string
    fields: { label: string; amount: string; confidence: number }[]
    confirm: string
    matches: string
  }
  suryaa: {
    question: string
    headline: string
    rows: { label: string; text: string; accent: boolean }[]
    sources: string[]
  }
  schedule: {
    title: string
    rows: { name: string; time: string; note: string }[]
    fridge: string
    fridgeNote: string
    critical: string
    footnote: string
  }
  rule: {
    quote: string
    blocks: { key: RuleBlockKey; label: string; text: string }[]
    checks: string[]
    dryRun: string
    approve: string
    pauseNote: string
  }
  alert: {
    message: string
    askWhy: string
    killSwitch: string
    automationOn: string
    automationStopped: string
    toggleLabel: string
    note: string
  }
  save: { stats: { figure: string; label: string; accent: boolean }[]; footnote: string }
  report: {
    title: string
    bestDay: string
    consents: { key: ConsentKey; label: string; note: string }[]
    footnote: string
  }
  channels: { title: string; items: Channel[] }
}

export const storyCardsContent: StoryCardsCopy = {
  forecast: { title: 'Tomorrow’s sun', place: 'Pune · Sunny', tomorrow: 'Tomorrow', battery: 'Battery' },
  capture: {
    title: 'Your home, right now',
    live: 'Live · updated 4 s ago',
    solar: 'Solar',
    home: 'Home',
    export: 'Export',
    footnote: 'Inverter, battery, meter and 6 smart plugs',
  },
  twin: {
    title: 'Your digital twin',
    balanceTitle: 'Energy balance',
    balanceBody: 'Sun + grid + battery = home load',
    sensors: [
      { name: 'Inverter', status: 'online', ok: true },
      { name: 'Grid meter', status: 'online', ok: true },
      { name: 'Battery', status: 'online', ok: true },
      { name: 'Weather sensor', status: 'stale · 25 min', ok: false },
    ],
  },
  battery: {
    title: 'Backup tonight',
    duration: '6 h 40 m',
    footnote: 'Now to midnight at your usual evening load',
  },
  bill: {
    status: 'Read',
    fields: [
      { label: 'Imported', amount: '64 kWh', confidence: 99 },
      { label: 'Exported', amount: '182 kWh', confidence: 97 },
      { label: 'Billing period', amount: 'Oct 12 – Nov 11', confidence: 64 },
    ],
    confirm: 'confirm',
    matches: 'Bill matches your meter',
  },
  suryaa: {
    question: 'Why was my bill higher?',
    headline: 'Imports after 7 pm rose 41%.',
    rows: [
      { label: 'Why', text: 'The geyser ran in your peak slot.', accent: false },
      { label: 'Do', text: 'Run it at 12:30 instead.', accent: false },
      { label: 'Worth', text: '~₹18 a day', accent: true },
    ],
    sources: ['Bill · Nov · p.1', 'Data 14:32 · high'],
  },
  schedule: {
    title: 'Best time to run',
    rows: [
      { name: 'Geyser', time: '12:30', note: 'Save ~₹18 versus 7 pm' },
      { name: 'Washer', time: '10:00', note: 'Save ~₹6 versus 6 pm' },
      { name: 'EV charger', time: '11:00', note: 'Save ~₹42 versus peak' },
    ],
    fridge: 'Fridge',
    fridgeNote: 'Locked. Never switched off.',
    critical: 'critical',
    footnote: 'Sample figures for a 5 kW home in Pune',
  },
  rule: {
    quote: '“When the battery is above 80% and it’s sunny, run the geyser for 30 minutes.”',
    blocks: [
      { key: 'when', label: 'When', text: 'battery > 80%' },
      { key: 'if', label: 'If', text: 'sunny' },
      { key: 'then', label: 'Then', text: 'geyser, 30 min' },
      { key: 'limits', label: 'Limits', text: 'once a day' },
    ],
    checks: ['Safety check', 'Conflict check'],
    dryRun: 'Dry run, last 7 days: 5 runs · 6.2 kWh · ₹49',
    approve: 'Approve rule',
    pauseNote: 'Pause or delete any time',
  },
  alert: {
    message: 'Panel string B is 18% below expected.',
    askWhy: 'Ask Suryaa why',
    killSwitch: 'Kill switch',
    automationOn: 'Automation on',
    automationStopped: 'All automation stopped',
    toggleLabel: 'Automation',
    note: 'Critical appliances are never switched off. One tap stops everything.',
  },
  save: {
    stats: [
      { figure: '₹2,340', label: 'saved this month', accent: true },
      { figure: '87%', label: 'self-powered', accent: false },
      { figure: '128', label: 'units banked', accent: false },
    ],
    footnote: 'Sample 5 kW home in Pune. Illustrative.',
  },
  report: {
    title: 'Who sees what',
    bestDay: 'Best day: Tuesday, 24.6 kWh',
    consents: [
      { key: 'installer', label: 'Installer access', note: 'System health only' },
      { key: 'memory', label: 'AI remembers my preferences', note: 'You can switch it off' },
      { key: 'share', label: 'Share summary card', note: 'Off by default' },
    ],
    footnote: 'Download or delete all your data any time.',
  },
  channels: {
    title: 'Everything lands in the app',
    items: [
      { name: 'Web', live: true },
      { name: 'Mobile', live: true },
      { name: 'Email', live: true },
      { name: 'WhatsApp · soon', live: false },
    ],
  },
}

/* ------------------------------------------------------------------------------------------------ */
/* 3D scene overlay labels                                                                           */
/* ------------------------------------------------------------------------------------------------ */

export type ApplianceKey = 'geyser' | 'washer' | 'ev' | 'fridge'

type SceneCopy = {
  heroChips: { forecast: string; battery: string }
  twinLabel: string
  homeLabel: string
  charging: string
  reserve: string
  prompts: string[]
  appliances: Record<ApplianceKey, string>
  locked: string
  safetyCheck: string
  conflictCheck: string
  before: string
  withVolta: string
  billScan: {
    meta: string
    reading: string
    fields: { label: string; amount: string }[]
    extracting: string
    found: string
  }
}

export const sceneContent: SceneCopy = {
  heroChips: { forecast: 'Tomorrow', battery: 'Battery' },
  twinLabel: 'Your digital twin',
  homeLabel: 'Your home',
  charging: 'charging +1.2 kW',
  reserve: '20% reserve',
  prompts: ['Will my battery last tonight?', 'What does error E04 mean?'],
  appliances: { geyser: 'Geyser', washer: 'Washer', ev: 'EV charger', fridge: 'Fridge' },
  locked: 'locked',
  safetyCheck: 'Safety check',
  conflictCheck: 'Conflict check',
  before: 'Before',
  withVolta: 'With Volta',
  billScan: {
    meta: 'MSEDCL · 2 pages · 184 KB',
    reading: 'Reading',
    fields: [
      { label: 'Units imported', amount: '64 kWh' },
      { label: 'Units exported', amount: '182 kWh' },
      { label: 'Billing period', amount: 'Oct 12 – Nov 11' },
    ],
    extracting: 'Extracting fields',
    found: '3 found',
  },
}

/* ------------------------------------------------------------------------------------------------ */
/* Sections below the story                                                                          */
/* ------------------------------------------------------------------------------------------------ */

type NumbersCopy = {
  label: string
  items: { figure: string; label: string }[]
  note: string
}

export const numbersContent: NumbersCopy = {
  label: 'Volta in numbers',
  items: [
    { figure: 'Up to 30%', label: 'more self-consumption' },
    { figure: '< 3 min', label: 'setup' },
    { figure: '24×7', label: 'monitoring' },
    { figure: '0', label: 'actions without consent' },
  ],
  note: 'Example figures, illustrative.',
}

export type FeatureKey = 'flow' | 'suryaa' | 'forecast' | 'bills' | 'automation' | 'alerts'
export type Feature = {
  key: FeatureKey
  title: string
  body: string
  span: 'wide' | 'tall' | 'base'
  /** Where the full story lives, for tiles that have a dedicated page. Each destination appears once. */
  link?: { label: string; href: string }
}

type FeaturesCopy = {
  eyebrow: string
  title: string
  items: Feature[]
  flowLabels: { solar: string; battery: string; home: string; grid: string }
  suryaaQuestions: string[]
}

export const featuresContent: FeaturesCopy = {
  eyebrow: 'Features',
  title: 'Everything your solar never told you.',
  items: [
    {
      key: 'flow',
      title: 'See every watt, live.',
      body: 'Sun, battery, grid and home on one animated picture, updated every few seconds.',
      span: 'wide',
      link: { label: 'See how it works', href: '/how-it-works' },
    },
    {
      key: 'suryaa',
      title: 'Plain answers with real numbers.',
      body: 'Ask Suryaa anything about your energy. Every figure comes from your own system.',
      span: 'tall',
      link: { label: 'Meet Suryaa', href: '/suryaa' },
    },
    {
      key: 'forecast',
      title: 'Know tomorrow’s sun today.',
      body: '24-hour solar forecast with a confidence band and a battery plan.',
      span: 'base',
    },
    {
      key: 'bills',
      title: 'Upload a bill. Find the leaks.',
      body: 'Volta reads your DISCOM bill and checks it against your meter.',
      span: 'base',
    },
    {
      key: 'automation',
      title: 'Smart, but on your terms.',
      body: 'Plain-language rules, dry-run on last week, active only when you approve.',
      span: 'base',
      link: { label: 'Safety & privacy', href: '/safety' },
    },
    {
      key: 'alerts',
      title: 'Problems caught before they cost you.',
      body: 'Under-performing panels, inverter faults and quiet sensors, explained.',
      span: 'wide',
    },
  ],
  flowLabels: { solar: 'Solar', battery: 'Battery', home: 'Home', grid: 'Grid' },
  suryaaQuestions: [
    'How much did I save this week?',
    'Will my battery last tonight?',
    'What does error E04 mean?',
  ],
}

type WhatIfCopy = {
  eyebrow: string
  title: string
  body: string
  addPanels: string
  yearlySavings: string
  payback: string
  /** `{years}` is replaced with the payback period. */
  paybackYears: string
  disclaimer: string
}

export const whatIfContent: WhatIfCopy = {
  eyebrow: 'What-if simulator',
  title: 'What if you add more panels?',
  body: 'Slide to see yearly savings and payback for a 5 kW home in Pune at ₹8.50 per unit. In the app, Volta uses your real tariff and history.',
  addPanels: 'Add panels',
  yearlySavings: 'Yearly savings',
  payback: 'Payback',
  paybackYears: '{years} yrs',
  disclaimer: 'Illustrative estimate. Not a quote.',
}

export type FaqItem = { q: string; a: string }

type FaqCopy = { eyebrow: string; title: string; items: FaqItem[] }

export const faqContent: FaqCopy = {
  eyebrow: 'FAQ',
  title: 'Questions, answered plainly.',
  items: [
    {
      q: 'Does Volta control my appliances without asking?',
      a: 'No. Volta only switches a device after you confirm it, or through a rule you approved. Critical appliances are never switched off automatically, and the kill switch stops everything in one tap.',
    },
    {
      q: 'Which inverters are supported?',
      a: 'Volta works with leading inverter brands sold in India and is adding more. During setup we check your model and tell you exactly what we can read.',
    },
    {
      q: 'What if the internet goes down?',
      a: 'Your solar system keeps working as normal. Volta shows the last known data with a clear “data is old” badge and catches up when the connection returns.',
    },
    {
      q: 'Is my data shared?',
      a: 'Only with people you allow. Installers see system health, never your chats, preferences or bills. You can download or delete all of your data any time.',
    },
    {
      q: 'Does it work without a battery?',
      a: 'Yes. On-grid homes get live monitoring, answers, forecasts, bill checks and appliance timing. Backup features appear when a battery is present.',
    },
    {
      q: 'How accurate are the savings numbers?',
      a: 'Every figure is calculated from your own meter readings and tariff, not guessed by AI. Suryaa only explains the numbers and shows how fresh the data is.',
    },
  ],
}

/* ------------------------------------------------------------------------------------------------ */
/* Shared marketing chrome: final call to action and footer                                         */
/* ------------------------------------------------------------------------------------------------ */

type FinalCtaCopy = { title: string; body: string; primary: string; secondary: string }

export const finalCtaContent: FinalCtaCopy = {
  title: 'Let your sun think for you.',
  body: 'Set up in about three minutes. Nothing runs without your say-so.',
  primary: 'Create free account',
  secondary: 'Talk to us',
}

/** A footer entry. Entries without `href` are placeholders until their pages exist. */
export type FooterLink = { label: string; href?: string }

type FooterCopy = {
  tagline: string
  madeIn: string
  columns: { title: string; links: FooterLink[] }[]
}

export const footerContent: FooterCopy = {
  tagline: 'AI energy co-pilot for solar homes. Your sun, fully understood.',
  madeIn: 'Made for sunny rooftops in India.',
  columns: [
    {
      title: 'Product',
      links: [
        { label: 'How it works', href: '/how-it-works' },
        { label: 'AI assistant (Suryaa)', href: '/suryaa' },
        { label: 'Safety & privacy', href: '/safety' },
        { label: 'Pricing', href: '/pricing' },
      ],
    },
    {
      title: 'Company',
      links: [
        { label: 'About' },
        { label: 'Installers', href: '/installers' },
        { label: 'Careers' },
        { label: 'Contact and support', href: '/contact' },
      ],
    },
    {
      title: 'Legal',
      links: [
        { label: 'Privacy' },
        { label: 'Terms' },
        { label: 'Data deletion', href: '/contact?topic=privacy' },
        { label: 'Security' },
      ],
    },
  ],
}
