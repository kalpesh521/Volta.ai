import { useEffect, useState, type ComponentType } from 'react'
import {
  CloudIcon,
  CloudLightningIcon,
  CloudMoonIcon,
  CloudRainIcon,
  CloudSunIcon,
  FogIcon,
  MoonIcon,
  SunIcon,
  ThermometerIcon,
} from '@/components/ui/icons'
import { clockLabel } from '@/features/energy/freshness'
import { useHomeTimeZone, useLiveEnergy } from '@/features/energy/queries'
import {
  daylight,
  isModelledWeather,
  skyCondition,
  skyPhrase,
  weatherGlyph,
  type WeatherGlyph,
} from '@/features/energy/weatherView'
import { cn } from '@/lib/cn'

const GLYPH: Record<WeatherGlyph, ComponentType<{ size?: number }>> = {
  sun: SunIcon,
  moon: MoonIcon,
  cloud_sun: CloudSunIcon,
  cloud_moon: CloudMoonIcon,
  cloud: CloudIcon,
  fog: FogIcon,
  rain: CloudRainIcon,
  storm: CloudLightningIcon,
  thermometer: ThermometerIcon,
}

/** Day/night is re-checked this often so the icon flips around sunrise/sunset without new readings. */
const DAYLIGHT_RECHECK_MS = 5 * 60_000

/**
 * Temperature + an icon for the sky at the home right now (sun/moon by local daylight). Hidden without weather.
 * `className` owns the display utility (default `inline-flex`) so callers can hide it responsively.
 */
export function WeatherChip({ className = 'inline-flex' }: { className?: string }) {
  const { data: live } = useLiveEnergy()
  const timeZone = useHomeTimeZone()
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), DAYLIGHT_RECHECK_MS)
    return () => clearInterval(id)
  }, [])

  const weather = live?.weather
  if (!weather || !Number.isFinite(weather.temperature_c)) return null

  const sky = skyCondition(weather.weather_code, weather.cloud_cover_percent)
  const light = daylight(weather, live.location, now, timeZone)
  const Glyph = GLYPH[weatherGlyph(sky, light.isDay)]
  const modelled = isModelledWeather(weather)
  const temp = `${modelled ? '~' : ''}${Math.round(weather.temperature_c)}°C`

  const sun =
    light.sunrise !== null && light.sunset !== null
      ? `Sunrise ${clockLabel(light.sunrise, light.sunrise, timeZone)}, sunset ${clockLabel(light.sunset, light.sunset, timeZone)}`
      : light.source === 'fixed_window'
        ? 'Day/night is approximate'
        : null
  const origin = modelled ? 'Modelled weather, live forecast unavailable' : 'Open-Meteo forecast'
  const place = live.location?.label || live.location?.name
  const description = [
    `${skyPhrase(sky, light.isDay)}, ${Math.round(weather.temperature_c)}°C${place ? ` in ${place}` : ''}`,
    sun,
    origin,
  ]
    .filter(Boolean)
    .join(' · ')

  return (
    <span
      title={description}
      className={cn('items-center gap-1.5 text-[11px] whitespace-nowrap text-ink-2', className)}
    >
      <span aria-hidden className="inline-flex items-center gap-1.5">
        <Glyph size={15} /> {temp}
      </span>
      <span className="sr-only">{description}</span>
    </span>
  )
}
