import type { ApplianceRow } from '@/features/energy/flowView'

/** Where the full appliance list lives; Live Flow scrolls to and focuses it when opened with this hash. */
export const APPLIANCES_ANCHOR = 'appliances'
export const APPLIANCES_HREF = `/app/flow#${APPLIANCES_ANCHOR}`

/** Colour of the status dot for each activity; `none` is a device with no reading. */
export const ACTIVITY_DOT: Record<'on' | 'standby' | 'off' | 'none', string> = {
  on: 'bg-success',
  standby: 'bg-solar',
  off: 'bg-mute/50',
  none: 'border border-line bg-transparent',
}

export const activityOf = (row: ApplianceRow) => (row.state.kind === 'not_metered' ? 'none' : row.state.activity)
