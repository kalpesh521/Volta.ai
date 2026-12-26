import type { LiveEnergy } from '@/api/endpoints/energy'
import type { Notification } from '@/api/endpoints/notifications'
import { freshForMs } from '@/features/energy/freshness'

/** Same freshness limit as the backend alert rules (`STALE_AFTER_SECONDS`), for demo data; see `freshForMs`. */
export const STALE_AFTER_MS = 5 * 60_000
/** The weather feed updates hourly; older than this it is stale. */
export const WEATHER_STALE_AFTER_MS = 2 * 60 * 60_000

/** "partial" (a real inverter that reports some values, not all) is healthy; only these mean broken data. */
const UNHEALTHY_QUALITY = new Set(['missing', 'disconnected', 'degraded'])
const BATTERY_FAULT_STATES = new Set(['fault', 'error', 'disconnected', 'offline'])

export type SourceState = 'ok' | 'stale' | 'fault' | 'absent'
export type DataSource = { name: string; state: SourceState; detail?: string }

export const SOURCE_LABEL: Record<SourceState, string> = {
  ok: 'Online',
  stale: 'Stale',
  fault: 'Fault',
  absent: 'Not installed',
}

const ageMs = (iso: string | null | undefined, now: Date) => {
  const at = iso ? Date.parse(iso) : NaN
  return Number.isFinite(at) ? now.getTime() - at : Infinity
}

/**
 * The home's data sources and whether each is healthy right now. Health is about the data (fresh, plausible, no
 * fault), never about the grid being up: a power cut is an alert, not a broken meter.
 */
export function dataSources(
  live: LiveEnergy | null | undefined,
  opts: {
    batteryPresent: boolean | null
    gridConnected: boolean | null
    now?: Date
    /** The inverter connection's poll interval; a real inverter is fresh for two of them. */
    pollIntervalS?: number | null
  },
): DataSource[] {
  const now = opts.now ?? new Date()
  const fresh =
    !!live && ageMs(live.timestamp, now) <= freshForMs(live.data_source, opts.pollIntervalS, STALE_AFTER_MS)
  const quality = (live?.data_quality ?? '').toLowerCase()
  const inverter: DataSource = !fresh
    ? { name: 'Inverter', state: 'stale', detail: 'No recent reading' }
    : UNHEALTHY_QUALITY.has(quality)
      ? { name: 'Inverter', state: 'fault', detail: `Data ${quality}` }
      : { name: 'Inverter', state: 'ok' }

  let battery: DataSource
  if (opts.batteryPresent === false) battery = { name: 'Battery', state: 'absent' }
  else if (live?.battery.fault_code) battery = { name: 'Battery', state: 'fault', detail: `Code ${live.battery.fault_code}` }
  else if (live && BATTERY_FAULT_STATES.has(live.battery.status.toLowerCase()))
    battery = { name: 'Battery', state: 'fault', detail: live.battery.status }
  // A level the inverter does not report is not a fault and never a low battery: the source is fine, just partial.
  else if (fresh && live && live.battery.soc_percent === null)
    battery = { name: 'Battery', state: 'ok', detail: 'Level not reported' }
  else battery = { name: 'Battery', state: fresh ? 'ok' : 'stale' }

  const meter: DataSource =
    opts.gridConnected === false
      ? { name: 'Grid meter', state: 'absent' }
      : { name: 'Grid meter', state: fresh && !UNHEALTHY_QUALITY.has(quality) ? 'ok' : 'stale' }

  const weatherFresh = !!live?.weather && ageMs(live.weather.timestamp, now) <= WEATHER_STALE_AFTER_MS
  const weather: DataSource = { name: 'Weather service', state: weatherFresh ? 'ok' : 'stale' }

  const devices = (live?.devices ?? []).slice(0, 4).map<DataSource>((d) => ({
    name: d.device_name,
    state: !fresh ? 'stale' : d.current_state === 'offline' ? 'fault' : 'ok',
  }))
  return [inverter, battery, meter, weather, ...devices]
}

/** "4/5": healthy sources over the sources the home actually has. */
export function onlineCount(sources: readonly DataSource[]) {
  const present = sources.filter((s) => s.state !== 'absent')
  return { online: present.filter((s) => s.state === 'ok').length, total: present.length }
}

/** Alerts vs updates; `category` is absent on payloads older than the split (then: everything is an alert). */
export const isUpdate = (n: Pick<Notification, 'kind'> & { category?: string }) => n.category === 'update'
