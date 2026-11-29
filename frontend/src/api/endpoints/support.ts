import { request } from '../http'

/** Must match `SupportTopic` in backend/app/modules/support/schemas.py. */
export const SUPPORT_TOPICS = [
  'general',
  'account',
  'setup',
  'bills',
  'automation',
  'privacy',
  'installer',
] as const

export type SupportTopic = (typeof SUPPORT_TOPICS)[number]

export type ContactRequest = {
  name: string
  email: string
  topic: SupportTopic
  subject: string
  message: string
  /** Honeypot: always empty for people. */
  website: string
}

export type ContactReceipt = { reference: string; created_at: string }

export const supportApi = {
  // Public endpoint: a token is sent when present so a signed-in request is linked to the account.
  contact: (body: ContactRequest) => request<ContactReceipt>('/support/contact', { method: 'POST', body }),
}
