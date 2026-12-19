import type { Home, HomeList, OnboardingSummary } from '@/api/endpoints/onboarding'

/** Route that starts the onboarding wizard for a brand-new home. */
export const ADD_HOME_PATH = '/onboarding/panels?new=1'

/** localStorage key holding the last home a user chose to view. */
export const activeHomeStorageKey = (userId: string) => `volta-active-home:${userId}`

/**
 * Pick which home the app should show.
 * Order: the stored choice (if that home still exists) → the account's primary → the first home.
 * Returns null when the account has no homes yet (a brand-new user mid-onboarding).
 */
export function resolveActiveHome(list: HomeList | undefined, stored: string | null): string | null {
  const homes = list?.homes ?? []
  if (!homes.length) return null
  const exists = (id: string | null | undefined): id is string =>
    !!id && homes.some((home) => home.household_id === id)
  if (exists(stored)) return stored
  if (exists(list?.primary_household_id)) return list.primary_household_id
  return homes.find((home) => home.is_primary)?.household_id ?? homes[0]!.household_id
}

/** True when the active selection is no longer valid for this list and must be re-resolved. */
export const needsResolve = (list: HomeList | undefined, activeId: string | null) =>
  resolveActiveHome(list, activeId) !== activeId

const city = (location: string | null | undefined) => location?.split(',')[0]?.trim() || null

/** Short human name for a home: its city, or "Home N" when no location was given. */
export function homeLabel(home: Home, homes: readonly Home[]): string {
  const name = city(home.location)
  if (name) return name
  const index = homes.findIndex((item) => item.household_id === home.household_id)
  return `Home ${index + 1}`
}

/** System summary like "5 kW Hybrid"; capacity only when the home's summary has loaded. */
export function homeSystemLabel(home: Home, summary?: OnboardingSummary | null): string {
  const system = summary?.system
  // A partial summary (an older API, a failed field) must never read "undefined kW undefined".
  if (system && Number.isFinite(system.inverter_capacity_kw) && system.system_type) {
    return `${system.inverter_capacity_kw} kW ${system.system_type}`
  }
  return home.system_type
}

/** The top-bar chip text, e.g. "5 kW Hybrid · Pune". */
export function homeChipLabel(home: Home, homes: readonly Home[], summary?: OnboardingSummary | null) {
  return `${homeSystemLabel(home, summary)} · ${homeLabel(home, homes)}`
}

/** A completed home to send the user back to: the primary if it is set up, else the first set-up one. */
export function fallbackCompleteHome(list: HomeList | undefined, excludeId: string | null): Home | null {
  const candidates = (list?.homes ?? []).filter((home) => home.is_complete && home.household_id !== excludeId)
  return candidates.find((home) => home.household_id === list?.primary_household_id) ?? candidates[0] ?? null
}
