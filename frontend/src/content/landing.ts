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

export const STOPS: readonly Stop[] = [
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
]

export const NAV_LINKS = [
  { label: 'How it works', href: '#how-it-works' },
  { label: 'Suryaa', href: '#suryaa' },
  { label: 'Safety', href: '#safety' },
  { label: 'Installers', href: '#installers' },
] as const

export type Feature = { key: string; title: string; body: string; span: 'wide' | 'tall' | 'base' }

export const FEATURES: readonly Feature[] = [
  {
    key: 'flow',
    title: 'See every watt, live.',
    body: 'Sun, battery, grid and home on one animated picture, updated every few seconds.',
    span: 'wide',
  },
  {
    key: 'suryaa',
    title: 'Plain answers with real numbers.',
    body: 'Ask Suryaa anything about your energy. Every figure comes from your own system.',
    span: 'tall',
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
  },
  {
    key: 'alerts',
    title: 'Problems caught before they cost you.',
    body: 'Under-performing panels, inverter faults and quiet sensors, explained.',
    span: 'wide',
  },
]

export const ANSWER_PARTS = [
  { key: 'observation', label: 'Observation', text: 'Your battery is at 78% and charging at 1.2 kW.' },
  {
    key: 'explanation',
    label: 'Explanation',
    text: 'At your usual evening load of 1.1 kW, that lasts until about 02:40.',
  },
  {
    key: 'recommendation',
    label: 'Recommendation',
    text: 'Shift the geyser to 1 pm and gain 1.5 h of backup tonight.',
  },
  { key: 'impact', label: 'Estimated impact', text: '~₹18 saved today · 2.1 kWh not bought at peak.' },
] as const

export const HOW_IT_WORKS = [
  {
    step: '01',
    title: 'Connect your system',
    body: 'Link your inverter, battery and meter. Volta starts reading within minutes.',
  },
  {
    step: '02',
    title: 'Tell Volta about your home',
    body: 'A 3-minute setup: panels, battery, tariff and the appliances that must never switch off.',
  },
  {
    step: '03',
    title: 'Get answers, savings and safe automation',
    body: 'Live picture, plain answers, forecasts and rules that only run when you say so.',
  },
] as const

export const SAFETY_PILLARS = [
  {
    key: 'approve',
    title: 'You approve every action',
    body: 'Nothing is switched without your confirmation or a rule you approved.',
  },
  {
    key: 'lock',
    title: 'Critical appliances locked',
    body: 'The fridge and anything you mark critical are never switched off automatically.',
  },
  { key: 'kill', title: 'One-tap kill switch', body: 'Stop all automation instantly, from any screen.' },
  {
    key: 'privacy',
    title: 'Your data, your control',
    body: 'Installers see system health, never your conversations. Delete everything any time.',
  },
] as const

export const NUMBERS = [
  { value: 'Up to 30%', label: 'more self-consumption' },
  { value: '< 3 min', label: 'setup' },
  { value: '24×7', label: 'monitoring' },
  { value: '0', label: 'actions without consent' },
] as const

export const TESTIMONIALS = [
  {
    quote:
      'I finally know why the bill was high. The geyser moved to lunchtime and the import dropped in a week.',
    name: 'Priya N.',
    meta: 'Pune · 5 kW Hybrid',
  },
  {
    quote:
      'During the last outage it told us we had six hours left and kept the fridge and Wi-Fi running. No panic.',
    name: 'Arjun M.',
    meta: 'Delhi · 6 kW Hybrid',
  },
  {
    quote: 'I like that nothing turns on by itself unless I approved the rule. The dry run sold me.',
    name: 'Sneha K.',
    meta: 'Bengaluru · 4 kW On-grid',
  },
] as const

export const FAQS = [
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
] as const

export const FOOTER_COLUMNS = [
  { title: 'Product', links: ['Live energy flow', 'Ask Suryaa', 'Insights', 'Automation', 'Bills'] },
  { title: 'Company', links: ['About', 'Installers', 'Careers', 'Contact'] },
  { title: 'Legal', links: ['Privacy', 'Terms', 'Data deletion', 'Security'] },
  { title: 'Social', links: ['LinkedIn', 'X', 'YouTube', 'Instagram'] },
] as const
