/** Wording reused across the consent page and Settings → AI apps. */
export const AI_APPS_COPY = {
  consent: {
    pageTitle: 'Sign in to Volta',
    unverified: 'Unverified app',
    unverifiedHint:
      'Volta has not checked who made this app. Only continue if you started this from an AI app you use.',
    homeLegend: 'Choose a home',
    homeHint: 'It can only see this home.',
    scopesLegend: 'What it can do',
    sensitiveNote: 'It can ask to switch devices. Nothing switches until you confirm it in Volta.',
    noScopes: 'Choose at least one permission to allow.',
    allow: 'Allow',
    deny: 'Deny',
    leaving: 'Sending you back…',
    expired: 'This sign-in link has expired or is invalid. Start again from your AI app.',
    answered: 'This request was already answered.',
    network: 'Can’t reach Volta right now. Check your connection and try again.',
    unknown: 'Something went wrong loading this request.',
    badRedirect: 'Volta could not send you back to the app. Start again from your AI app.',
    timeUp: 'This request has timed out. Start again from your AI app.',
    noHomes: 'Set up a home in Volta before connecting an AI app.',
  },
  settings: {
    disconnectedNote: 'It loses access immediately.',
    tokenWarning: 'Treat it like a password; anyone with it can read this home’s data.',
    oauthNote:
      'Apps that support sign-in (claude.ai, ChatGPT, Claude Code, VS Code, Cursor) open “Sign in to Volta” automatically the first time.',
  },
} as const
