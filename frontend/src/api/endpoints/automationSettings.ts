import { request } from '../http'

/** The home's automation kill switch, as stored on the server (`/v2/assistant/automation-settings`). */
export type AutomationSettings = {
  household_id: string
  paused: boolean
  paused_at: string | null
  paused_by: string | null
  /** Device actions that were waiting for confirmation and were cancelled by this pause (only on a PUT). */
  cancelled_confirmations: number
}

const scope = (householdId?: string | null) => (householdId ? { household_id: householdId } : undefined)

export const automationSettingsApi = {
  get: (householdId?: string | null) =>
    request<AutomationSettings>('/v2/assistant/automation-settings', { query: scope(householdId) }),
  setPaused: (paused: boolean, householdId?: string | null) =>
    request<AutomationSettings>('/v2/assistant/automation-settings', {
      method: 'PUT',
      body: { paused },
      query: scope(householdId),
    }),
}
