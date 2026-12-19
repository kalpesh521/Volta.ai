import { request } from '../http'

export type AnswerBody = {
  observation: string
  explanation: string
  recommendation: string
  estimated_impact: string
  data_time: string | null
}

export type ActionStatus =
  | 'rejected'
  | 'awaiting_confirmation'
  | 'expired'
  | 'cancelled'
  | 'queued'
  | 'applied'
  | 'failed'

/** Where a proposal came from: Ask Suryaa in the app, or an outside AI assistant connected over MCP. */
export type ActionOrigin = 'app' | 'mcp'

/** A document the outside assistant read before asking (MCP only; see docs/multi-agent/23-mcp-server.md §3). */
export type ProvenanceSource = {
  kind: string
  ref: string
  title: string
  page: number | null
  trust: 'trusted' | 'untrusted'
}

/** The provenance gate's verdict on an MCP proposal: `warn` means the request may have been planted by a document. */
export type ActionProvenance = {
  verdict: 'allow' | 'warn'
  reasons: string[]
  sources: ProvenanceSource[]
}

export type ActionAuditEntry = { event: string; command_id: string | null; created_at: string }

export type ActionProposal = {
  proposal_id: string
  status: ActionStatus
  device: string | null
  command: string | null
  duration_minutes: number | null
  level_percent: number | null
  reasons: string[]
  /** Safety check name → outcome, as `device_action/safety.py` reports it. */
  checks: Record<string, 'pass' | 'fail' | 'not_applicable' | 'blocked' | 'off'>
  message: string
  expires_at: string | null
  // The fields below are optional on the wire: older responses (and chat answers) leave them out.
  /** Defaults to 'app' when absent. */
  origin?: ActionOrigin
  /** The MCP client's name, e.g. "claude-desktop". */
  origin_client?: string | null
  /** The request as it was written. */
  request_text?: string | null
  /** MCP proposals only. */
  provenance?: ActionProvenance | null
  created_at?: string | null
  audit?: ActionAuditEntry[]
}

export type ListActionsParams = {
  /** Only this status; `awaiting_confirmation` returns only rows that can still be confirmed. Omit for any status. */
  status?: ActionStatus
  /** 1..50 on the server. */
  limit?: number
  householdId?: string | null
}

export type SupervisorResponse = {
  household_id: string
  question: string
  conversation_id: string | null
  answer: AnswerBody
  confidence: 'high' | 'medium' | 'low'
  warnings: string[]
  tools_used: string[]
  data_freshness: {
    status: 'fresh' | 'stale' | 'missing'
    data_time: string | null
    age_seconds: number | null
  } | null
  sources: { document_id: string; title: string; doc_type: string; page: number | null; excerpt: string }[]
  route: 'single' | 'multi' | 'exclusive' | 'refusal'
  proposal: ActionProposal | null
}

export type Conversation = {
  id: string
  household_id: string
  title: string
  turns: number
  created_at: string
  last_active_at: string
}
export type ConversationMessage = {
  id: string
  role: 'user' | 'assistant'
  content: string
  created_at: string
  answer?: AnswerBody | null
  route?: string | null
  confidence?: SupervisorResponse['confidence'] | null
}

export type MemoryItem = {
  id: string
  kind: 'preference' | 'appliance_habit' | 'goal' | 'equipment' | 'other'
  text: string
  source: string
  created_at: string
  updated_at: string
  last_used_at: string | null
  expires_at: string | null
}

export type MemoryList = {
  household_id: string
  items: MemoryItem[]
  count: number
  max_items: number
  item_max_chars: number
}

/** The caller's "Save my Suryaa chats" switch. `available` is false when the server keeps no history at all. */
export type HistorySettings = {
  save_chats: boolean
  available: boolean
  retention_days: number
}

export type ConversationListResponse = {
  conversations: Conversation[]
  count: number
  retention_days: number
  /** The caller's own switch: false means new chats are not being added to this list. */
  save_chats: boolean
}

/** Memory is per home: `household_id` picks one of the caller's homes, omitted = their primary home. */
const homeQuery = (householdId?: string | null) => (householdId ? { household_id: householdId } : undefined)

const listConversations = (householdId: string | null) =>
  request<ConversationListResponse>('/v2/assistant/conversations', {
    query: { limit: 30, household_id: householdId },
  })

export const assistantApi = {
  /** All of the caller's conversations (every home). Takes no argument so it can be a `queryFn` as is. */
  conversations: () => listConversations(null),
  /** Only that home's conversations. */
  conversationsForHome: (householdId: string | null) => listConversations(householdId),
  messages: (conversationId: string) =>
    request<{ conversation_id: string; messages: ConversationMessage[] }>(
      `/v2/assistant/conversations/${conversationId}/messages`,
    ),
  deleteConversation: (conversationId: string) =>
    request<void>(`/v2/assistant/conversations/${conversationId}`, { method: 'DELETE' }),
  deleteAllConversations: () =>
    request<{ deleted_conversations: number }>('/v2/assistant/conversations', { method: 'DELETE' }),
  historySettings: () => request<HistorySettings>('/v2/assistant/conversations/settings'),
  setHistorySettings: (save_chats: boolean) =>
    request<HistorySettings>('/v2/assistant/conversations/settings', { method: 'PUT', body: { save_chats } }),
  memory: (householdId?: string | null) =>
    request<MemoryList>('/v2/assistant/memory', { query: homeQuery(householdId) }),
  addMemory: (text: string, householdId?: string | null) =>
    request<{ item: MemoryItem; created: boolean; masked: string[] }>('/v2/assistant/memory', {
      method: 'POST',
      body: { text },
      query: homeQuery(householdId),
    }),
  updateMemory: (id: string, text: string, householdId?: string | null) =>
    request<MemoryItem>(`/v2/assistant/memory/${id}`, {
      method: 'PATCH',
      body: { text },
      query: homeQuery(householdId),
    }),
  deleteMemory: (id: string, householdId?: string | null) =>
    request<void>(`/v2/assistant/memory/${id}`, { method: 'DELETE', query: homeQuery(householdId) }),
  clearMemory: (householdId?: string | null) =>
    request<{ deleted: number }>('/v2/assistant/memory', { method: 'DELETE', query: homeQuery(householdId) }),
  /** The caller's device actions, newest first, from any source (Ask Suryaa or an MCP assistant). */
  listActions: ({ status, limit, householdId }: ListActionsParams = {}) =>
    request<ActionProposal[]>('/assistant/actions', {
      query: { status, limit, household_id: householdId },
    }),
  getAction: (proposalId: string, householdId?: string | null) =>
    request<ActionProposal>(`/assistant/actions/${proposalId}`, { query: homeQuery(householdId) }),
  /** `householdId` is the home the proposal was made for (the server also accepts any of the caller's homes). */
  confirmAction: (proposalId: string, confirmed: boolean, householdId?: string | null) =>
    request<ActionProposal>(`/assistant/actions/${proposalId}/confirm`, {
      method: 'POST',
      body: { confirmed },
      query: homeQuery(householdId),
    }),
  rejectAction: (proposalId: string, householdId?: string | null) =>
    request<ActionProposal>(`/assistant/actions/${proposalId}/reject`, {
      method: 'POST',
      query: homeQuery(householdId),
    }),
}
