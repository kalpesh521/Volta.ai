import { describe, expect, it } from 'vitest'
import type { DailySummary, LiveEnergy } from '@/api/endpoints/energy'
import { isGridDown, selfPowered } from './derive'

const live = (grid: string, available?: boolean) =>
  ({ grid: { status: grid, ...(available === undefined ? {} : { available }) } }) as unknown as LiveEnergy
const day = (consumption: number, imported: number, readings = 10) =>
  ({ home_consumption_kwh: consumption, grid_import_kwh: imported, reading_count: readings }) as DailySummary

describe('energy derivations', () => {
  it('computes self-powered share from daily totals', () => {
    expect(selfPowered(day(10, 1.3))).toBeCloseTo(87)
    expect(selfPowered(day(10, 1.3), 'hybrid')).toBeCloseTo(87)
    expect(selfPowered(day(10, 12))).toBe(0)
    expect(selfPowered(day(0, 0))).toBeNull()
    expect(selfPowered(day(10, 1, 0))).toBeNull()
    expect(selfPowered(null)).toBeNull()
  })

  it('has no self-powered share for an off-grid home', () => {
    expect(selfPowered(day(10, 0), 'off_grid')).toBeNull()
  })

  it('detects grid outages from status text', () => {
    expect(isGridDown(live('outage'))).toBe(true)
    expect(isGridDown(live('grid_down'))).toBe(true)
    expect(isGridDown(live('connected'))).toBe(false)
    expect(isGridDown(live('off_grid'))).toBe(false)
    expect(isGridDown(live('islanded'))).toBe(true)
    expect(isGridDown(live('disconnected'))).toBe(true)
    expect(isGridDown(undefined)).toBe(false)
  })

  it('prefers the server grid.available flag when the payload has it', () => {
    expect(isGridDown(live('connected', false))).toBe(true)
    expect(isGridDown(live('outage', true))).toBe(false)
    expect(isGridDown(live('off_grid', false))).toBe(false)
  })

  it('treats almost no consumption as "not enough data"', () => {
    expect(selfPowered(day(0.01, 0))).toBeNull()
  })
})
