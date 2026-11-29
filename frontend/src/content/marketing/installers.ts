/**
 * Copy for the public "For installers" page (/installers).
 * Every statement here comes from the UI design brief (B5, B6, C8, C12, C14, D4 item 8)
 * or the landing page copy. Do not add partner tiers, commissions, counts or testimonials.
 */

export const INSTALLERS_FORM_ID = 'partner-form'

export type Severity = 'high' | 'medium' | 'low'

export type ExampleAlert = { severity: Severity; title: string; meta: string }

export type AccessStep = { title: string; body: string }

export type MaintainFeatureKey = 'alerts' | 'anomalies' | 'faults' | 'sensors' | 'balance'

export type MaintainFeature = { key: MaintainFeatureKey; title: string; body: string }

type InstallersCopy = {
  hero: {
    eyebrow: string
    title: string
    body: string
    primaryCta: string
    secondaryCta: { label: string; href: string }
  }
  /** Example alerts from the brief's sample data. Always shown labelled as illustrative. */
  exampleAlerts: ExampleAlert[]
  severityLabels: Record<Severity, string>
  heroPreview: { title: string; caption: string; illustrative: string }
  accessScope: {
    eyebrow: string
    title: string
    body: string
    canSee: { title: string; items: string[] }
    cannotSee: { title: string; items: string[] }
    role: { title: string; body: string }
  }
  accessFlow: { eyebrow: string; title: string; body: string; steps: AccessStep[] }
  maintain: {
    eyebrow: string
    title: string
    body: string
    features: MaintainFeature[]
  }
  comingSoon: { badge: string; title: string; body: string }
  partnerEnquiry: { eyebrow: string; title: string; body: string }
}

export const installersContent: InstallersCopy = {
  hero: {
    eyebrow: 'For installers',
    title: 'Give your customers a smarter system.',
    body: 'See health and faults, never private data. Volta gives solar installation and maintenance partners the system health, inverter details and warnings they need to diagnose and maintain, with the homeowner in charge of access.',
    primaryCta: 'Become a partner',
    secondaryCta: { label: 'Safety & privacy', href: '/safety' },
  },
  exampleAlerts: [
    { severity: 'high', title: 'Inverter fault E04', meta: '10:12' },
    { severity: 'medium', title: 'Panel string B 18% below expected', meta: 'Under-performance' },
    { severity: 'low', title: 'Weather sensor stale for 25 min', meta: 'Sensor health' },
  ],
  severityLabels: { high: 'High', medium: 'Medium', low: 'Low' },
  heroPreview: { title: 'Installer view', caption: 'System health', illustrative: 'Illustrative' },
  accessScope: {
    eyebrow: 'What you see',
    title: 'Health and faults. Never private data.',
    body: 'Homeowners trust Volta because their home stays theirs. Your installer view shows exactly what you need to keep a system running, and nothing personal.',
    canSee: {
      title: 'Installers can see',
      items: ['System health', 'Inverter details and faults', 'Warnings and sensor status'],
    },
    cannotSee: {
      title: 'Installers can’t see',
      items: ['Chats with Suryaa', 'Preferences', 'Bills'],
    },
    role: {
      title: 'What you can do',
      body: 'Diagnose and maintain the systems you look after.',
    },
  },
  accessFlow: {
    eyebrow: 'How access works',
    title: 'The homeowner decides. Always.',
    body: 'Installer and maintenance access is granted and revoked by the owner from their privacy settings, with a clear statement of what you can and can’t see.',
    steps: [
      {
        title: 'The owner grants access',
        body: 'Your customer turns on installer and maintenance access in Volta. Sharing with an installer is their consent choice.',
      },
      {
        title: 'You see system health',
        body: 'Health, inverter details and faults, warnings and sensor status for that home, so you can diagnose and maintain.',
      },
      {
        title: 'The owner can revoke any time',
        body: 'Access can be removed whenever the owner chooses. Their chats, preferences and bills are never part of it.',
      },
    ],
  },
  maintain: {
    eyebrow: 'Built for maintenance',
    title: 'Spot problems before your customer calls.',
    body: 'The same alerts and health checks that give homeowners peace of mind help you find and fix faults faster.',
    features: [
      {
        key: 'alerts',
        title: 'Alerts by severity',
        body: 'Active alerts marked High, Medium or Low, each with a title, description and time.',
      },
      {
        key: 'anomalies',
        title: 'Anomaly detection',
        body: 'Under-performing panels, unusual consumption, battery degrading and inverter faults.',
      },
      {
        key: 'faults',
        title: 'Inverter fault codes explained',
        body: 'Inverter details and fault codes in plain language, so a code is a starting point, not a mystery.',
      },
      {
        key: 'sensors',
        title: 'Sensor & data source health',
        body: 'Each sensor shown as online, stale or offline, with its last-seen time.',
      },
      {
        key: 'balance',
        title: 'Energy balance check',
        body: 'Confirms sun + grid + battery = home load, so you know the data is consistent.',
      },
    ],
  },
  comingSoon: {
    badge: 'Coming soon',
    title: 'Installer fleet console',
    body: 'System health, inverter faults and warnings across the homes you look after, in one place.',
  },
  partnerEnquiry: {
    eyebrow: 'Partner with Volta',
    title: 'Offer Volta to your customers.',
    body: 'Tell us about your installation or maintenance business and how you’d like to work with Volta. A real person from our team will reply.',
  },
}
