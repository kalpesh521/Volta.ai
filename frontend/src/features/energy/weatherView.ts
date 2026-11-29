import type { LiveEnergy, WeatherRecord } from '@/api/endpoints/energy'

/**
 * Weather chip logic: what the sky is doing (from the WMO weather code, else cloud cover) and whether it is day or
 * night at the home right now. Day/night uses, in order: the reading's sunrise/sunset, the reading's `is_day`, a
 * solar-position estimate from the home's coordinates, and finally a fixed 06:00–18:30 local window.
 */

export type SkyCondition =
  'clear' | 'partly_cloudy' | 'cloudy' | 'fog' | 'drizzle' | 'rain' | 'thunderstorm' | 'snow' | 'unknown'

export const SKY_LABEL: Record<SkyCondition, string> = {
  clear: 'Clear',
  partly_cloudy: 'Partly cloudy',
  cloudy: 'Cloudy',
  fog: 'Fog',
  drizzle: 'Drizzle',
  rain: 'Rain',
  thunderstorm: 'Thunderstorm',
  snow: 'Snow',
  unknown: 'Weather',
}

/** WMO 4677 code (as used by Open-Meteo); cloud cover only when the code is missing. */
export function skyCondition(code: number | null | undefined, cloudCoverPct?: number | null): SkyCondition {
  if (code !== null && code !== undefined) {
    if (code <= 1) return 'clear'
    if (code === 2) return 'partly_cloudy'
    if (code === 3) return 'cloudy'
    if (code === 45 || code === 48) return 'fog'
    if (code >= 51 && code <= 57) return 'drizzle'
    if ((code >= 61 && code <= 67) || (code >= 80 && code <= 82)) return 'rain'
    if ((code >= 71 && code <= 77) || code === 85 || code === 86) return 'snow'
    if (code >= 95 && code <= 99) return 'thunderstorm'
  }
  if (cloudCoverPct === null || cloudCoverPct === undefined || !Number.isFinite(cloudCoverPct))
    return 'unknown'
  if (cloudCoverPct < 25) return 'clear'
  if (cloudCoverPct < 70) return 'partly_cloudy'
  return 'cloudy'
}

export type DaylightSource = 'sun_times' | 'reading' | 'solar_position' | 'fixed_window'
export type Daylight = {
  isDay: boolean
  source: DaylightSource
  sunrise: number | null
  sunset: number | null
}

/** Fallback window when nothing better is known: documented approximation for India, not a measurement. */
export const FALLBACK_SUNRISE_MIN = 6 * 60
export const FALLBACK_SUNSET_MIN = 18 * 60 + 30

/** Minutes past local midnight of `at` in `timeZone` (browser zone if the name is unknown). */
export function minutesOfDay(at: number, timeZone: string) {
  let parts: Intl.DateTimeFormatPart[]
  try {
    parts = new Intl.DateTimeFormat('en-GB', {
      hour: '2-digit',
      minute: '2-digit',
      hourCycle: 'h23',
      timeZone,
    }).formatToParts(at)
  } catch {
    const d = new Date(at)
    return d.getHours() * 60 + d.getMinutes()
  }
  const get = (type: string) => Number(parts.find((p) => p.type === type)?.value ?? 0)
  return get('hour') * 60 + get('minute')
}

const toMs = (value: string | null | undefined) => {
  if (!value) return null
  const ms = Date.parse(value)
  return Number.isNaN(ms) ? null : ms
}

const between = (m: number, start: number, end: number) => m >= start && m < end

/**
 * Sunrise and sunset (epoch ms) on the UTC calendar day of `at`, from the NOAA solar-position approximation
 * (accurate to a few minutes away from the poles). Null during polar day/night.
 */
export function solarTimes(at: number, latitude: number, longitude: number) {
  const date = new Date(at)
  const dayStart = Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), date.getUTCDate())
  const dayOfYear = Math.floor((dayStart - Date.UTC(date.getUTCFullYear(), 0, 1)) / 86_400_000) + 1
  const gamma = ((2 * Math.PI) / 365) * (dayOfYear - 1)
  const eqTime =
    229.18 *
    (0.000075 +
      0.001868 * Math.cos(gamma) -
      0.032077 * Math.sin(gamma) -
      0.014615 * Math.cos(2 * gamma) -
      0.040849 * Math.sin(2 * gamma))
  const decl =
    0.006918 -
    0.399912 * Math.cos(gamma) +
    0.070257 * Math.sin(gamma) -
    0.006758 * Math.cos(2 * gamma) +
    0.000907 * Math.sin(2 * gamma) -
    0.002697 * Math.cos(3 * gamma) +
    0.00148 * Math.sin(3 * gamma)
  const lat = (latitude * Math.PI) / 180
  const cosH =
    Math.cos((90.833 * Math.PI) / 180) / (Math.cos(lat) * Math.cos(decl)) - Math.tan(lat) * Math.tan(decl)
  if (cosH < -1 || cosH > 1) return null
  const hourAngle = (Math.acos(cosH) * 180) / Math.PI
  const sunriseMin = 720 - 4 * (longitude + hourAngle) - eqTime
  const sunsetMin = 720 - 4 * (longitude - hourAngle) - eqTime
  return { sunrise: dayStart + sunriseMin * 60_000, sunset: dayStart + sunsetMin * 60_000 }
}

export function daylight(
  weather: Pick<WeatherRecord, 'sunrise' | 'sunset' | 'is_day'> | null | undefined,
  location: Pick<NonNullable<LiveEnergy['location']>, 'latitude' | 'longitude'> | null | undefined,
  now: number,
  timeZone: string,
): Daylight {
  const nowMin = minutesOfDay(now, timeZone)
  const sunrise = toMs(weather?.sunrise)
  const sunset = toMs(weather?.sunset)
  // The reading's sun times are for its own day; sunrise/sunset move only minutes a day, so compare clock times.
  if (sunrise !== null && sunset !== null) {
    const isDay = between(nowMin, minutesOfDay(sunrise, timeZone), minutesOfDay(sunset, timeZone))
    return { isDay, source: 'sun_times', sunrise, sunset }
  }
  if (typeof weather?.is_day === 'boolean')
    return { isDay: weather.is_day, source: 'reading', sunrise: null, sunset: null }
  const lat = location?.latitude
  const lon = location?.longitude
  if (typeof lat === 'number' && typeof lon === 'number' && Number.isFinite(lat) && Number.isFinite(lon)) {
    const times = solarTimes(now, lat, lon)
    if (times) {
      const isDay = between(
        nowMin,
        minutesOfDay(times.sunrise, timeZone),
        minutesOfDay(times.sunset, timeZone),
      )
      return { isDay, source: 'solar_position', ...times }
    }
  }
  return {
    isDay: between(nowMin, FALLBACK_SUNRISE_MIN, FALLBACK_SUNSET_MIN),
    source: 'fixed_window',
    sunrise: null,
    sunset: null,
  }
}

export type WeatherGlyph =
  'sun' | 'moon' | 'cloud_sun' | 'cloud_moon' | 'cloud' | 'fog' | 'rain' | 'storm' | 'thermometer'

/** Clear → sun / moon, partly cloudy → cloud with sun / moon, heavier weather looks the same day or night. */
export function weatherGlyph(sky: SkyCondition, isDay: boolean): WeatherGlyph {
  switch (sky) {
    case 'clear':
      return isDay ? 'sun' : 'moon'
    case 'partly_cloudy':
      return isDay ? 'cloud_sun' : 'cloud_moon'
    case 'cloudy':
    case 'snow':
      return 'cloud'
    case 'fog':
      return 'fog'
    case 'drizzle':
    case 'rain':
      return 'rain'
    case 'thunderstorm':
      return 'storm'
    default:
      // Unknown sky: don't draw a sun or moon that would claim a clear sky.
      return 'thermometer'
  }
}

/** True when the weather came from the simulator's modelled climate rather than the Open-Meteo forecast. */
export const isModelledWeather = (weather: Pick<WeatherRecord, 'source'>) =>
  !!weather.source && weather.source !== 'open-meteo'

/** "Clear night", "Partly cloudy", "Rain". Time of day is only named where it changes the icon. */
export function skyPhrase(sky: SkyCondition, isDay: boolean) {
  if (sky === 'clear') return isDay ? 'Clear sky' : 'Clear night'
  if (sky === 'partly_cloudy') return isDay ? 'Partly cloudy' : 'Partly cloudy night'
  return SKY_LABEL[sky]
}
