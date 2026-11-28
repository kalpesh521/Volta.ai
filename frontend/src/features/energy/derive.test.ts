import { describe, expect, it } from 'vitest'
import type { DailySummary, LiveEnergy } from '@/api/endpoints/energy'
import { backupHours, formatHours, isGridDown, selfPowered } from './derive'

const live = (over: Partial<LiveEnergy['battery']>, load = 1, grid = 'connected') =>
  ({
    battery: { energy_available_kwh: 8, ...over },
    load: { power_kw: load },
    grid: { status: grid },
  }) as unknown as LiveEnergy

describe('energy derivations', () => {
  it('computes self-powered share from daily totals', () => {
    expect(selfPowered({ home_consumption_kwh: 10, grid_import_kwh: 1.3 } as DailySummary)).toBeCloseTo(87)
    expect(selfPowered({ home_consumption_kwh: 0, grid_import_kwh: 0 } as DailySummary)).toBeNull()
  })

  it('estimates backup above the reserve', () => {
    expect(backupHours(live({ energy_available_kwh: 8 }, 1), 20, 10)).toBeCloseTo(6)
    expect(formatHours(6.666)).toBe('6 h 40 m')
    expect(formatHours(null)).toBe('—')
  })

  it('detects grid outages from status text', () => {
    expect(isGridDown(live({}, 1, 'outage'))).toBe(true)
    expect(isGridDown(live({}, 1, 'connected'))).toBe(false)
  })
})
