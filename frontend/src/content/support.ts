import type { SupportTopic } from '@/api/endpoints/support'

/** Public support details. Keep in sync with backend SUPPORT_INBOX_EMAIL and SUPPORT_REPLY_TIME. */
export const SUPPORT_EMAIL = 'support@volta.ai'
export const SUPPORT_REPLY_TIME = 'within one business day'
export const SUPPORT_HOURS = 'Mon to Sat, 9:00 to 18:00 IST'

export type HelpTopic = { topic: SupportTopic; title: string; body: string }

/** Zod messages for the contact form. `{min}` / `{max}` are replaced with the schema limits. */
export type ContactValidationCopy = {
  emailRequired: string
  emailInvalid: string
  nameRequired: string
  nameTooLong: string
  topicRequired: string
  subjectRequired: string
  subjectTooLong: string
  messageTooShort: string
  messageTooLong: string
}

export type SupportCopy = {
  page: {
    eyebrow: string
    title: string
    intro: string
    typicalReply: string
    hours: string
    getHelpFaster: string
    popularTopics: string
    suryaa: { title: string; body: string; open: string; signInToAsk: string }
    emailSupport: { title: string; body: string }
    installers: { title: string; body: string; action: string }
  }
  /**
   * "Popular topics": each one pre-selects the form topic. The installer topic is deliberately absent:
   * it has its own "Installers and partners" channel card on the contact page.
   */
  helpTopics: HelpTopic[]
  topicLabels: Record<SupportTopic, string>
  form: {
    title: string
    intro: string
    nameLabel: string
    namePlaceholder: string
    emailLabel: string
    emailPlaceholder: string
    topicLabel: string
    subjectLabel: string
    subjectPlaceholder: string
    messageLabel: string
    messagePlaceholder: string
    submit: string
    sending: string
    rateLimited: string
    failed: string
  }
  sent: {
    title: string
    bodyBefore: string
    bodyAfter: string
    referenceLabel: string
    referenceHint: string
    sendAnother: string
  }
  validation: ContactValidationCopy
}

export const supportContent: SupportCopy = {
  page: {
    eyebrow: 'Help & support',
    title: 'How can we help?',
    intro:
      'Questions about your system, your bill or your account? Ask Suryaa for an instant answer, or send our team a message and a real person will reply.',
    typicalReply: `Typical reply ${SUPPORT_REPLY_TIME}`,
    hours: SUPPORT_HOURS,
    getHelpFaster: 'Get help faster',
    popularTopics: 'Popular topics',
    suryaa: {
      title: 'Ask Suryaa',
      body: 'Instant answers about your solar, battery and bills, with real numbers from your system.',
      open: 'Open Suryaa',
      signInToAsk: 'Sign in to ask',
    },
    emailSupport: { title: 'Email support', body: 'Write to us any time. A real person will reply.' },
    installers: {
      title: 'Installers and partners',
      body: 'Offer Volta to your customers. You see system health and faults, never their private data.',
      action: 'Talk to partnerships',
    },
  },
  helpTopics: [
    {
      topic: 'setup',
      title: 'Connecting your system',
      body: 'Inverter brands, onboarding steps and data that looks missing or old.',
    },
    {
      topic: 'bills',
      title: 'Bills and tariff',
      body: 'Bill upload, mismatches with your meter, net metering and ToD slots.',
    },
    {
      topic: 'automation',
      title: 'Automation and safety',
      body: 'Rules, dry runs, critical appliances and the kill switch.',
    },
    {
      topic: 'general',
      title: 'Alerts and system health',
      body: 'Inverter fault codes, under-performing panels, outages and backup hours.',
    },
    {
      topic: 'account',
      title: 'Account and sign-in',
      body: 'Password reset, Google sign-in, email verification and family access.',
    },
    {
      topic: 'privacy',
      title: 'Privacy and your data',
      body: 'Consent, installer access, downloading or deleting your data.',
    },
  ],
  topicLabels: {
    general: 'General question',
    account: 'Account and sign-in',
    setup: 'Connecting my system',
    bills: 'Bills and tariff',
    automation: 'Automation and safety',
    privacy: 'Privacy and my data',
    installer: 'Installer or partner enquiry',
  },
  form: {
    title: 'Send us a message',
    intro: `We reply ${SUPPORT_REPLY_TIME}. Fields marked * are required.`,
    nameLabel: 'Full name *',
    namePlaceholder: 'Enter your name',
    emailLabel: 'Email address *',
    emailPlaceholder: 'Enter your email',
    topicLabel: 'What is this about? *',
    subjectLabel: 'Subject *',
    subjectPlaceholder: 'My bill looks higher than expected',
    messageLabel: 'Message *',
    messagePlaceholder: 'Tell us what happened, what you expected, and when it started.',
    submit: 'Send message',
    sending: 'Sending',
    rateLimited: 'You’ve sent several messages in a short time. Please try again in a little while.',
    failed: 'Could not send your message. Please try again.',
  },
  sent: {
    title: 'Message sent',
    bodyBefore: 'Thanks. We’ve emailed a confirmation to ',
    bodyAfter: ` and will reply ${SUPPORT_REPLY_TIME}.`,
    referenceLabel: 'Your reference',
    referenceHint: 'Mention it if you write to us again about this.',
    sendAnother: 'Send another message',
  },
  validation: {
    emailRequired: 'Enter your email address',
    emailInvalid: 'Enter a valid email address',
    nameRequired: 'Please enter your name.',
    nameTooLong: 'Keep your name under {max} characters.',
    topicRequired: 'Choose what this is about.',
    subjectRequired: 'Add a short subject.',
    subjectTooLong: 'Keep the subject under {max} characters.',
    messageTooShort: 'Tell us a little more (at least {min} characters).',
    messageTooLong: 'Keep your message under {max} characters.',
  },
}
