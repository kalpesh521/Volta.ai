import { describe, expect, it } from 'vitest'
import type { BestTime } from '@/api/endpoints/insights'
import { axisLabels, batteryHeadline, savingLabel } from './forecastView'

const hours = Array.from({ length: 24 }, (_, i) => `${String((i + 7) % 24).padStart(2, '0')}:00`)

describe('axisLabels', () => {
  it('labels the start, quarters and end of the real series, not a fixed 00-24 axis', () => {
    expect(axisLabels(hours)).toEqual(['07', '13', '19', '00', '06'])
    expect(axisLabels(['09:00'])).toEqual(['09:00'])
  })
})

describe('batteryHeadline', () => {
  const plan = (socs: number[]) => ({
    reserve_percent: 20,
    capacity_kwh: 9,
    points: socs.map((soc, i) => ({ hour: hours[i] ?? '', at: '', soc })),
  })

  it('says when the battery is full', () => {
    expect(batteryHeadline(plan([40, 70, 100, 90]))).toBe('Full ~09:00 · reserve 20%')
  })

  it('gives the peak when it never fills', () => {
    expect(batteryHeadline(plan([40, 84.4, 60]))).toBe('Peaks 84% ~08:00 · reserve 20%')
    expect(batteryHeadline(plan([]))).toBe('reserve 20%')
  })
})

describe('savingLabel', () => {
  const item = (saving_inr: number | null): BestTime => ({
    appliance: 'Washing machine', window: '11:00-12:00', usual_start: '07:00', saving_inr, unverified: true, basis: '',
  })

  it('states rupees per run with the unit', () => {
    expect(savingLabel(item(12.4))).toBe('~₹12 per run')
  })

  it('never shows ₹0 as a saving', () => {
    expect(savingLabel(item(0))).toBe('Already the cheapest')
    expect(savingLabel(item(null))).toBe('Fits your load limit')
  })
})
