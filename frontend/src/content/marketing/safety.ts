/**
 * Copy for the /safety marketing page ("Safety & privacy").
 *
 * Source of truth: docs/design/volta-ui-design-brief.md (B3, B4, B6, C7, C8, C12, Part D chapter 5,
 * Part F safety microcopy). The FAQ entries were copied verbatim from the landing FAQ. Do not add claims
 * that are not in the brief: no certifications, encryption details, hosting locations, audits or invented
 * numbers. Sample values appear only inside mock-ups that are labelled "Illustrative".
 */

export type KillSwitchDeviceKey = 'fridge' | 'geyser' | 'battery'
export type AutomationModeKey = 'manual' | 'suggest' | 'assisted' | 'auto'
export type SafetyLayerKey = 'checks' | 'critical' | 'reserve' | 'confirm' | 'rules' | 'kill'
export type RuleStepKey = 'describe' | 'safety' | 'conflict' | 'dry-run' | 'approve'
export type OutageFeatureKey = 'hours' | 'essential' | 'simulate'
export type ConsentKey = 'recommendations' | 'installer' | 'memory' | 'improvement'
export type RoleKey = 'owner' | 'family' | 'installer' | 'admin'
export type DataRightKey = 'download' | 'delete' | 'documents'
export type FreshnessTone = 'live' | 'stale' | 'offline'

/** Initial state of the illustrative consent switches (language-independent). */
export const CONSENT_DEFAULTS: Readonly<Record<ConsentKey, boolean>> = {
  recommendations: true,
  installer: true,
  memory: false,
  improvement: false,
}

type Heading = { eyebrow: string; title: string; body: string }
type Titled<K extends string> = { key: K; title: string; body: string }
type Named<K extends string> = { key: K; name: string; body: string }

type SafetyCopy = {
  /** No hero buttons: the page closes with the shared FinalCta band, so the actions appear once. */
  hero: Heading
  /** Hero aside: local-only kill switch demo (Part G kill switch, Part F safety microcopy). */
  killSwitch: {
    tag: string
    title: string
    switchLabel: string
    on: string
    stopped: string
    onNote: string
    stoppedBanner: string
    badge: string
    devices: { key: KillSwitchDeviceKey; name: string; status: string; critical: boolean }[]
    pausedStatus: string
  }
  modes: Heading & { items: Named<AutomationModeKey>[] }
  layers: Heading & { items: Titled<SafetyLayerKey>[] }
  /** Rule builder pipeline (C7). */
  rules: { title: string; steps: Named<RuleStepKey>[] }
  /** Illustrative confirmation card (C7 device actions, Part G confirmation card). */
  confirmationCard: {
    tag: string
    request: string
    title: string
    fields: { label: string; text: string }[]
    checklist: string[]
    confirm: string
    cancel: string
    expiry: string
  }
  /** Part F safety microcopy, shown as examples of what Volta tells you. */
  messages: { title: string; items: string[] }
  outage: Heading & { features: Titled<OutageFeatureKey>[] }
  outageCard: {
    tag: string
    title: string
    status: string
    backupLabel: string
    backupValue: string
    essentialLabel: string
    essential: string[]
    action: string
  }
  privacy: Heading
  consent: {
    tag: string
    title: string
    note: string
    items: { key: ConsentKey; label: string; body: string }[]
  }
  roles: {
    title: string
    body: string
    caption: string
    columns: { role: string; see: string; do: string }
    rows: { key: RoleKey; role: string; see: string; do: string; highlight: boolean }[]
  }
  dataRights: Titled<DataRightKey>[]
  honestData: {
    title: string
    body: string
    tag: string
    states: { key: FreshnessTone; tone: FreshnessTone; text: string }[]
  }
  faq: { eyebrow: string; title: string; items: { q: string; a: string }[] }
}

export const safetyContent: SafetyCopy = {
  hero: {
    eyebrow: 'Safety & privacy',
    title: 'Safe by design.',
    body: 'Critical appliances are never switched off. Battery reserve is never crossed. One tap stops everything.',
  },
  killSwitch: {
    tag: 'Illustrative',
    title: 'Kill switch',
    switchLabel: 'Automation (demo, controls nothing)',
    on: 'Automation ON',
    stopped: 'Automation STOPPED',
    onNote: 'Runs only the rules you approved.',
    stoppedBanner: 'All automation stopped. Switch automation back on to resume.',
    badge: 'Deterministic safety checks apply before any device command.',
    devices: [
      { key: 'fridge', name: 'Fridge', status: 'Critical · locked', critical: true },
      { key: 'geyser', name: 'Geyser', status: 'Rule: when battery > 80% and sunny', critical: false },
      { key: 'battery', name: 'Battery', status: 'Reserve 20% · never crossed', critical: true },
    ],
    pausedStatus: 'Paused',
  },
  modes: {
    eyebrow: 'You stay in charge',
    title: 'Smart, but on your terms.',
    body: 'Nothing in your home is switched without your confirmation or a rule you approved. Pick how much Volta does with one tap.',
    items: [
      { key: 'manual', name: 'Manual', body: 'Volta only informs; you do everything.' },
      { key: 'suggest', name: 'Suggest', body: 'Volta recommends; you act.' },
      { key: 'assisted', name: 'Assisted', body: 'Volta prepares actions; you confirm each one.' },
      { key: 'auto', name: 'Auto within rules', body: 'Volta runs only the rules you approved.' },
    ],
  },
  layers: {
    eyebrow: 'Safety layers',
    title: 'Every command passes the same checks.',
    body: 'Automation you approve, can preview, can test against last week’s data, and can stop at any time with one kill switch.',
    items: [
      {
        key: 'checks',
        title: 'Deterministic safety checks',
        body: 'Safety checks apply before any device command, every time.',
      },
      {
        key: 'critical',
        title: 'Critical appliances locked',
        body: 'The fridge and anything you mark critical are never switched off automatically.',
      },
      {
        key: 'reserve',
        title: 'Battery reserve never crossed',
        body: 'If an action would drop your battery below your reserve, Suryaa won’t do it.',
      },
      {
        key: 'confirm',
        title: 'Confirm every device action',
        body: 'Ask Suryaa to switch a device and you get a confirmation card first. It expires after 2 minutes for safety.',
      },
      {
        key: 'rules',
        title: 'Rules checked before you approve',
        body: 'Each rule is safety-checked, conflict-checked and dry-run on your last 7 days before you approve it.',
      },
      {
        key: 'kill',
        title: 'Kill switch always visible',
        body: 'Stop all automation instantly, from any screen.',
      },
    ],
  },
  rules: {
    title: 'How a rule goes live',
    steps: [
      {
        key: 'describe',
        name: 'Describe',
        body: 'Type a rule in plain words. Suryaa turns it into WHEN / IF / THEN / LIMITS blocks.',
      },
      {
        key: 'safety',
        name: 'Safety check',
        body: 'Device exists, not a critical appliance, sane thresholds.',
      },
      { key: 'conflict', name: 'Conflict check', body: 'Warns if it clashes with another rule.' },
      { key: 'dry-run', name: 'Dry run', body: 'See how often it would have run over the last 7 days.' },
      {
        key: 'approve',
        name: 'Approve',
        body: 'Only then does it activate. Pause, edit or delete any time.',
      },
    ],
  },
  confirmationCard: {
    tag: 'Illustrative',
    request: '“Turn on the pump.”',
    title: 'Confirm device action',
    fields: [
      { label: 'Device', text: 'Pump' },
      { label: 'Action', text: 'Turn on' },
      { label: 'Duration', text: '30 min' },
      { label: 'Battery impact', text: 'Stays above 20% reserve' },
    ],
    checklist: ['Not a critical appliance', 'Battery reserve protected', 'No conflicting rule'],
    confirm: 'Yes, turn it on',
    cancel: 'No, cancel',
    expiry: 'Expires in 2 min',
  },
  messages: {
    title: 'What Volta tells you',
    items: [
      'This appliance is marked critical and will never be switched off automatically.',
      'This would drop your battery below your 20% reserve, so Suryaa won’t do it.',
      'Confirmation expired for your safety. Ask again to continue.',
      'All automation stopped. Turn the kill switch off to resume.',
    ],
  },
  outage: {
    eyebrow: 'Outage protection',
    title: 'Ready before the grid drops.',
    body: 'Families shouldn’t have to guess how long the battery will last. Volta shows it, protects what matters first, and lets you rehearse.',
    features: [
      {
        key: 'hours',
        title: 'Backup hours left',
        body: 'Know exactly how many hours of backup you have, before the grid drops.',
      },
      {
        key: 'essential',
        title: 'Essential loads first',
        body: 'In an outage, essential loads are protected first.',
      },
      {
        key: 'simulate',
        title: 'Simulate an outage',
        body: 'Rehearse with the simulate-outage button, so there are no surprises on the night.',
      },
    ],
  },
  outageCard: {
    tag: 'Illustrative',
    title: 'Outage & backup',
    status: 'Grid is connected, no outage detected.',
    backupLabel: 'Backup if the grid fails',
    backupValue: 'About 6 h 40 m',
    essentialLabel: 'Protected first',
    essential: ['Fridge (critical)', 'Pump'],
    action: 'Simulate outage',
  },
  privacy: {
    eyebrow: 'Privacy',
    title: 'Your home’s data belongs to you.',
    body: 'You decide who sees what, what data is used, and you can delete everything.',
  },
  consent: {
    tag: 'Illustrative',
    title: 'Consent settings',
    note: 'Each one is a separate switch in your account. This preview changes nothing.',
    items: [
      {
        key: 'recommendations',
        label: 'Use my data for recommendations',
        body: 'Lets Volta suggest better times to run appliances.',
      },
      {
        key: 'installer',
        label: 'Share with my installer',
        body: 'System health only. Grant or revoke any time.',
      },
      { key: 'memory', label: 'AI memory of my preferences', body: 'Suryaa remembers your preferences.' },
      { key: 'improvement', label: 'Product improvement', body: 'Help make Volta better.' },
    ],
  },
  roles: {
    title: 'Who sees what',
    body: 'Installers see system health, never your chats, preferences or bills.',
    caption: 'Roles inside the Volta app and what each one can see and do',
    columns: { role: 'Role', see: 'Can see', do: 'Can do' },
    rows: [
      {
        key: 'owner',
        role: 'Owner',
        see: 'Everything',
        do: 'Everything, including approving automation and device actions',
        highlight: false,
      },
      {
        key: 'family',
        role: 'Family member',
        see: 'Dashboard, alerts, chat',
        do: 'Ask questions; no device control unless the owner allows it',
        highlight: false,
      },
      {
        key: 'installer',
        role: 'Installer',
        see: 'System health, inverter details, warnings',
        do: 'Diagnose and maintain. Cannot see chat, preferences or bills',
        highlight: true,
      },
      {
        key: 'admin',
        role: 'Admin',
        see: 'Platform-wide health',
        do: 'Monitoring, kill switches, support',
        highlight: false,
      },
    ],
  },
  dataRights: [
    {
      key: 'download',
      title: 'Download my data',
      body: 'Take a copy of your household’s data whenever you want it.',
    },
    {
      key: 'delete',
      title: 'Delete my account and data',
      body: 'Full erasure of your account and everything in it, any time.',
    },
    {
      key: 'documents',
      title: 'Documents stay private',
      body: 'Manuals, warranty cards and bills you upload are private to the household.',
    },
  ],
  honestData: {
    title: 'Honest about data',
    body: 'If data is old or missing, Volta says so instead of pretending.',
    tag: 'Illustrative',
    states: [
      { key: 'live', tone: 'live', text: 'Live · updated 3 s ago' },
      { key: 'stale', tone: 'stale', text: 'Data is 12 min old, so answers may be less precise' },
      {
        key: 'offline',
        tone: 'offline',
        text: 'Can’t reach your inverter. Showing last known data from 09:14.',
      },
    ],
  },
  faq: {
    eyebrow: 'FAQ',
    title: 'Safety questions, answered plainly.',
    items: [
      {
        q: 'Does Volta control my appliances without asking?',
        a: 'No. Volta only switches a device after you confirm it, or through a rule you approved. Critical appliances are never switched off automatically, and the kill switch stops everything in one tap.',
      },
      {
        q: 'What if the internet goes down?',
        a: 'Your solar system keeps working as normal. Volta shows the last known data with a clear “data is old” badge and catches up when the connection returns.',
      },
      {
        q: 'Is my data shared?',
        a: 'Only with people you allow. Installers see system health, never your chats, preferences or bills. Suryaa chats are saved for 30 days with personal details hidden, and you can turn saving off or delete them any time. You can download or delete all of your data any time.',
      },
    ],
  },
}
