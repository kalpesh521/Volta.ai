type Scope = string | null

export const qk = {
  me: ['auth', 'me'] as const,
  emailPreferences: ['auth', 'email-preferences'] as const,
  onboarding: {
    status: (h: Scope) => ['onboarding', h, 'status'] as const,
    summary: (h: Scope) => ['onboarding', h, 'summary'] as const,
    homes: ['onboarding', 'homes'] as const,
  },
  energy: {
    all: (h: Scope) => ['energy', h] as const,
    live: (h: Scope) => ['energy', h, 'live'] as const,
    daily: (h: Scope, date: string) => ['energy', h, 'daily', date] as const,
    dailyRange: (h: Scope, from: string, to: string) => ['energy', h, 'daily-range', from, to] as const,
    hourly: (h: Scope, date: string) => ['energy', h, 'hourly', date] as const,
    profile: (h: Scope) => ['energy', h, 'profile'] as const,
    // The home's inverter connection. Under the energy prefix: whatever refreshes a home's energy refreshes it too.
    connection: (h: Scope) => ['energy', h, 'connection'] as const,
  },
  // The connector catalogue (SolarEdge, Fronius, webhook, ...). Never holds credentials: those live only in a form.
  connectors: {
    providers: (h: Scope) => ['connectors', h, 'providers'] as const,
  },
  // Per-home data: every key carries the home, so switching homes never shows another home's cached rows.
  recommendations: (h: Scope, status?: string) => ['recommendations', h, status ?? 'all'] as const,
  automations: (h: Scope) => ['automations', h] as const,
  notifications: (h: Scope) => ['notifications', h] as const,
  notificationsAll: ['notifications'] as const,
  // Device actions from every source (chat and MCP). `all` is the prefix a decision invalidates.
  actions: {
    all: ['assistant', 'actions'] as const,
    pending: (h: Scope) => ['assistant', 'actions', h, 'pending'] as const,
    recent: (h: Scope) => ['assistant', 'actions', h, 'recent'] as const,
    detail: (id: string, h: Scope) => ['assistant', 'actions', 'detail', id, h] as const,
  },
  reports: (kind?: string) => ['reports', kind ?? 'all'] as const,
  report: (id: string) => ['reports', 'detail', id] as const,
  documents: (h: Scope) => ['knowledge', 'documents', h] as const,
  documentsAll: ['knowledge', 'documents'] as const,
  memory: ['assistant', 'memory'] as const,
  memoryFor: (h: Scope) => ['assistant', 'memory', h] as const,
  conversations: ['assistant', 'conversations'] as const,
  // Under the `conversations` prefix on purpose: clearing history refreshes it too.
  historySettings: ['assistant', 'conversations', 'settings'] as const,
  conversationsFor: (h: Scope) => ['assistant', 'conversations', 'home', h] as const,
  conversation: (id: string) => ['assistant', 'conversations', id] as const,
  // AI apps over MCP. Connections and activity span every home (activity filters by one when asked); `all` is the
  // prefix a disconnect invalidates.
  mcp: {
    all: ['mcp'] as const,
    consent: (requestId: string) => ['mcp', 'consent', requestId] as const,
    info: ['mcp', 'info'] as const,
    connections: ['mcp', 'connections'] as const,
    activity: (h: Scope) => ['mcp', 'activity', h ?? 'all-homes'] as const,
  },
  admin: { platform: ['admin', 'platform'] as const, ready: ['admin', 'ready'] as const },
  sample: (name: string) => ['sample', name] as const,
}
