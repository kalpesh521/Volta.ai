import { describe, expect, it } from 'vitest'
import {
  daylight,
  isModelledWeather,
  minutesOfDay,
  skyCondition,
  skyPhrase,
  solarTimes,
  weatherGlyph,
} from './weatherView'

const TZ = 'Asia/Kolkata'
const ist = (hhmm: string) => Date.parse(`2026-11-29T${hhmm}:00+05:30`)
const PUNE = { latitude: 18.52, longitude: 73.86 }

describe('skyCondition', () => {
  it('maps WMO codes', () => {
    expect(skyCondition(0)).toBe('clear')
    expect(skyCondition(1)).toBe('clear')
    expect(skyCondition(2)).toBe('partly_cloudy')
    expect(skyCondition(3)).toBe('cloudy')
    expect(skyCondition(45)).toBe('fog')
    expect(skyCondition(53)).toBe('drizzle')
    expect(skyCondition(63)).toBe('rain')
    expect(skyCondition(81)).toBe('rain')
    expect(skyCondition(95)).toBe('thunderstorm')
  })

  it('falls back to cloud cover, else unknown', () => {
    expect(skyCondition(null, 10)).toBe('clear')
    expect(skyCondition(null, 50)).toBe('partly_cloudy')
    expect(skyCondition(undefined, 90)).toBe('cloudy')
    expect(skyCondition(null, null)).toBe('unknown')
    expect(skyCondition(42, undefined)).toBe('unknown')
  })
})

describe('weatherGlyph', () => {
  it('uses the moon at night and the sun by day', () => {
    expect(weatherGlyph('clear', true)).toBe('sun')
    expect(weatherGlyph('clear', false)).toBe('moon')
    expect(weatherGlyph('partly_cloudy', true)).toBe('cloud_sun')
    expect(weatherGlyph('partly_cloudy', false)).toBe('cloud_moon')
    expect(weatherGlyph('rain', false)).toBe('rain')
    expect(weatherGlyph('cloudy', true)).toBe('cloud')
    expect(weatherGlyph('unknown', true)).toBe('thermometer')
  })

  it('phrases the sky', () => {
    expect(skyPhrase('clear', false)).toBe('Clear night')
    expect(skyPhrase('rain', false)).toBe('Rain')
  })
})

describe('daylight', () => {
  const sun = { sunrise: '2026-11-29T06:54:00+05:30', sunset: '2026-11-29T17:58:00+05:30' }

  it('prefers the reading’s sunrise/sunset, compared in the home zone', () => {
    expect(daylight(sun, null, ist('12:00'), TZ)).toMatchObject({ isDay: true, source: 'sun_times' })
    expect(daylight(sun, null, ist('19:30'), TZ).isDay).toBe(false)
    expect(daylight(sun, null, ist('06:30'), TZ).isDay).toBe(false)
    // Sun times from yesterday's reading still decide today's clock.
    expect(daylight(sun, null, ist('19:30') + 86_400_000, TZ).isDay).toBe(false)
  })

  it('then the reading’s is_day flag', () => {
    expect(daylight({ is_day: false }, PUNE, ist('12:00'), TZ)).toMatchObject({
      isDay: false,
      source: 'reading',
    })
  })

  it('then a solar-position estimate from the coordinates', () => {
    const night = daylight({}, PUNE, ist('18:20'), TZ)
    expect(night).toMatchObject({ isDay: false, source: 'solar_position' })
    expect(daylight({}, PUNE, ist('07:15'), TZ).isDay).toBe(true)
  })

  it('finally a fixed 06:00–18:30 window', () => {
    expect(daylight(null, null, ist('18:20'), TZ)).toMatchObject({ isDay: true, source: 'fixed_window' })
    expect(daylight(null, null, ist('18:31'), TZ).isDay).toBe(false)
    expect(daylight(null, { latitude: null, longitude: null }, ist('05:59'), TZ).isDay).toBe(false)
  })
})

describe('solarTimes', () => {
  it('is within a few minutes of published Pune times (late Nov ≈ 06:54 / 17:58 IST)', () => {
    const times = solarTimes(ist('12:00'), PUNE.latitude, PUNE.longitude)!
    expect(Math.abs(minutesOfDay(times.sunrise, TZ) - (6 * 60 + 54))).toBeLessThanOrEqual(5)
    expect(Math.abs(minutesOfDay(times.sunset, TZ) - (17 * 60 + 58))).toBeLessThanOrEqual(5)
  })

  it('returns null in polar night', () => {
    expect(solarTimes(Date.parse('2026-12-21T12:00:00Z'), 80, 15)).toBeNull()
  })
})

describe('isModelledWeather', () => {
  it('flags non-Open-Meteo sources', () => {
    expect(isModelledWeather({ source: 'open-meteo' })).toBe(false)
    expect(isModelledWeather({ source: 'fallback' })).toBe(true)
    expect(isModelledWeather({})).toBe(false)
  })
})
