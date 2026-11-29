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
    hourly: (h: Scope, date: string) => ['energy', h, 'hourly', date] as const,
    profile: (h: Scope) => ['energy', h, 'profile'] as const,
  },
  recommendations: (status?: string) => ['recommendations', status ?? 'all'] as const,
  automations: ['automations'] as const,
  notifications: ['notifications'] as const,
  reports: (kind?: string) => ['reports', kind ?? 'all'] as const,
  report: (id: string) => ['reports', 'detail', id] as const,
  documents: ['knowledge', 'documents'] as const,
  memory: ['assistant', 'memory'] as const,
  memoryFor: (h: Scope) => ['assistant', 'memory', h] as const,
  conversations: ['assistant', 'conversations'] as const,
  conversation: (id: string) => ['assistant', 'conversations', id] as const,
  admin: { platform: ['admin', 'platform'] as const, ready: ['admin', 'ready'] as const },
  sample: (name: string) => ['sample', name] as const,
}
