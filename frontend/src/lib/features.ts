/**
 * Build-time feature switches, read once from the Vite environment.
 *
 * Paid plan tiers (Free / Plus / Pro) are hidden until the plans are decided (tracker Y-07): no pricing page, no
 * pricing link, no plan names or limits anywhere in the UI. Set `VITE_PLAN_TIERS_ENABLED=true` at build time (with
 * `PLAN_TIERS_ENABLED=true` on the backend) to bring them back.
 */

/** "true" or "1" (any case, surrounding spaces ignored) is on; anything else, or unset, is off. */
export function parseFlag(value: string | undefined): boolean {
  const text = value?.trim().toLowerCase()
  return text === 'true' || text === '1'
}

export const PLAN_TIERS_ENABLED: boolean = parseFlag(import.meta.env.VITE_PLAN_TIERS_ENABLED)
