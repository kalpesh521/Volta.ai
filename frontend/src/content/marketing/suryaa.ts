/**
 * Copy for the public "AI assistant (Suryaa)" page (/suryaa).
 *
 * Every statement here comes from docs/design/volta-ui-design-brief.md (B4, C3, C7, C10, C12, D2 chapter 3,
 * Part F, Part H) or src/content/landing.ts. Figures appear only inside mock-ups labelled "Illustrative".
 */

export type Cta = { label: string; href: string }

export type AnswerPartKey = 'observation' | 'explanation' | 'recommendation' | 'impact' | 'data'

export type AnswerPart = {
  key: AnswerPartKey
  label: string
  /** What this part of the answer card is for. */
  purpose: string
  /** Sample line shown in the illustrative card. */
  example: string
}

export type PrincipleKey = 'honest' | 'memory' | 'refusal' | 'feedback'

export type Principle = {
  key: PrincipleKey
  title: string
  body: string
  /** Optional sample line from the product, shown as a quote. */
  sample?: string
}

type SuryaaCopy = {
  illustrativeLabel: string
  comingSoonLabel: string
  /** Default title of the mock-up cards. */
  assistantName: string
  hero: {
    eyebrow: string
    title: string
    body: string
    primaryCta: Cta
    secondaryCta: Cta
    chat: { question: string; answer: string; dataTime: string; confidence: string }
  }
  answer: {
    eyebrow: string
    title: string
    body: string
    cardTitle: string
    question: string
    parts: readonly AnswerPart[]
    showNumbers: {
      label: string
      intro: string
      items: readonly { term: string; detail: string }[]
    }
  }
  prompts: {
    eyebrow: string
    title: string
    body: string
    prompts: readonly string[]
    thinkingLabel: string
    thinkingSteps: readonly string[]
  }
  documents: {
    eyebrow: string
    title: string
    body: string
    points: readonly string[]
    cited: { question: string; answer: string; sourceLabel: string; source: string }
    notFound: { question: string; answer: string }
  }
  principles: {
    eyebrow: string
    title: string
    body: string
    items: readonly Principle[]
  }
  actions: {
    eyebrow: string
    title: string
    body: string
    points: readonly string[]
    safetyBadge: string
    link: Cta
    card: {
      request: string
      title: string
      rows: readonly { label: string; detail: string }[]
      checklist: readonly string[]
      expiry: string
      confirm: string
      cancel: string
      expired: string
      reserve: string
    }
  }
  comingSoon: {
    title: string
    body: string
    items: readonly string[]
  }
}

export const suryaaContent: SuryaaCopy = {
  illustrativeLabel: 'Illustrative',
  comingSoonLabel: 'Coming soon',
  assistantName: 'Suryaa',
  hero: {
    eyebrow: 'AI assistant',
    title: 'Meet Suryaa. Ask anything.',
    body: 'Suryaa is the AI energy assistant built into Volta. Its name is Sanskrit for “the Sun”. Ask in plain language and get plain answers, with real numbers from your own system.',
    primaryCta: { label: 'Get started', href: '/register' },
    secondaryCta: { label: 'How it works', href: '/how-it-works' },
    chat: {
      question: 'How long will my battery last tonight?',
      answer: 'About 6 h 40 m at your usual evening load. Shift the geyser to 1 pm and gain 1.5 h.',
      dataTime: 'Based on data from 14:32',
      confidence: 'High confidence',
    },
  },
  answer: {
    eyebrow: 'Every answer',
    title: 'Every answer, the same five parts.',
    body: 'Every answer and recommendation shows what Suryaa saw, why it matters, what to do and what it’s worth. Then it tells you how fresh the data is.',
    cardTitle: 'Answer card',
    question: 'Will my battery last tonight?',
    parts: [
      {
        key: 'observation',
        label: 'Observation',
        purpose: 'What Suryaa sees in your data.',
        example: 'Your battery is at 78% and charging at 1.2 kW.',
      },
      {
        key: 'explanation',
        label: 'Explanation',
        purpose: 'Why it is happening.',
        example: 'At your usual evening load of 1.1 kW, that lasts until about 02:40.',
      },
      {
        key: 'recommendation',
        label: 'Recommendation',
        purpose: 'What to do.',
        example: 'Shift the geyser to 1 pm and gain 1.5 h of backup tonight.',
      },
      {
        key: 'impact',
        label: 'Estimated impact',
        purpose: '₹ and kWh saved.',
        example: '~₹18 saved today · 2.1 kWh not bought at peak.',
      },
      {
        key: 'data',
        label: 'Data time & confidence',
        purpose: 'When the data was read and how sure Suryaa is.',
        example: 'Based on data from 14:32 · High confidence',
      },
    ],
    showNumbers: {
      label: 'Show the numbers',
      intro: 'Open any answer to see what it was built from.',
      items: [
        { term: 'Facts used', detail: 'The readings behind every figure in the answer.' },
        { term: 'Sources', detail: 'Where each figure came from.' },
        { term: 'System checked', detail: 'Which part of your system Suryaa looked at.' },
      ],
    },
  },
  prompts: {
    eyebrow: 'What you can ask',
    title: 'Try asking…',
    body: 'Suggested prompts get you started, and follow-up chips appear after each answer. Or just type your own question.',
    prompts: [
      'How much did I save this week?',
      'Will my battery last tonight?',
      'Best time to run the washing machine today?',
      'Why did I import from the grid at noon?',
      'Is my system performing normally?',
      'What does error E04 mean?',
      'What if I add a 5 kWh battery?',
      'Why is my bill high this month?',
    ],
    thinkingLabel: 'While Suryaa works, you see what it is checking',
    thinkingSteps: [
      'Reading your live data…',
      'Checking battery and weather…',
      'Comparing with last week…',
      'Writing your answer…',
    ],
  },
  documents: {
    eyebrow: 'Your documents',
    title: 'Answers from your own documents, with the page.',
    body: 'Upload inverter manuals, warranty cards, installation reports and bills. Suryaa answers from them with page citations, so you can check the source yourself.',
    points: [
      'Answers from your inverter manual or warranty show source chips.',
      'If the answer isn’t in your documents, Suryaa says so.',
      'Documents are private to your household.',
    ],
    cited: {
      question: 'What does error E04 mean?',
      answer: 'Here is what your inverter manual says about error E04.',
      sourceLabel: 'Source',
      source: 'Growatt manual · p.42',
    },
    notFound: {
      question: 'Does my warranty cover the battery?',
      answer: 'I couldn’t find that in your documents, so I won’t guess.',
    },
  },
  principles: {
    eyebrow: 'How Suryaa works',
    title: 'Real numbers, never guesses. The AI only explains.',
    body: 'Every figure is calculated from your own meter readings and tariff, not made up by AI. Suryaa explains the numbers and shows where they came from.',
    items: [
      {
        key: 'honest',
        title: 'Honest about data',
        body: 'If data is old or missing, Suryaa says so instead of pretending.',
        sample: 'Data is 12 min old, so answers may be less precise.',
      },
      {
        key: 'memory',
        title: 'Remembers your preferences',
        body: 'Suryaa remembers how you like to run your home. AI memory of preferences is a consent toggle you control.',
        sample: 'You prefer running the washing machine before 10 am.',
      },
      {
        key: 'refusal',
        title: 'Safe refusals',
        body: 'Off-topic or unsafe requests get a polite, clear decline.',
        sample:
          'I can help with your home’s energy, solar, bills and appliances. That one’s outside what I can do.',
      },
      {
        key: 'feedback',
        title: 'Your feedback on every answer',
        body: 'Thumbs up or down on every answer.',
      },
    ],
  },
  actions: {
    eyebrow: 'You stay in charge',
    title: 'Device actions only after you confirm.',
    body: 'Nothing in your home is switched without your confirmation or a rule you approved. Ask Suryaa to switch a device and it shows a confirmation card first.',
    points: [
      'The card shows the device, the action, the duration and the battery impact.',
      'Confirmations expire after 2 minutes for safety.',
      'Critical appliances are never switched off automatically. Battery reserve is never crossed.',
    ],
    safetyBadge: 'Deterministic safety checks apply before any device command.',
    link: { label: 'Read about safety & privacy', href: '/safety' },
    card: {
      request: 'Turn on the pump.',
      title: 'Confirm device action',
      rows: [
        { label: 'Device', detail: 'Pump · 1 kW' },
        { label: 'Action', detail: 'Turn on' },
      ],
      checklist: ['Device exists', 'Not a critical appliance', 'Battery reserve protected'],
      expiry: 'Expires in 2:00',
      confirm: 'Yes, turn it on',
      cancel: 'No, cancel',
      expired: 'Confirmation expired for your safety. Ask again to continue.',
      reserve: 'This would drop your battery below your 20% reserve, so Suryaa won’t do it.',
    },
  },
  comingSoon: {
    title: 'More ways to talk to Suryaa.',
    body: 'Today you ask Suryaa inside the Volta app, in English. These are on the way:',
    items: ['Replies in Hindi, Marathi and Hinglish', 'Voice', 'WhatsApp channel'],
  },
}
