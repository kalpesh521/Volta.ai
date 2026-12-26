import { memo, type ReactNode } from 'react'
import type { EnergyProfile, LiveEnergy } from '@/api/endpoints/energy'
import { Badge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { Estimated } from '@/components/app/Estimated'
import { NotReported } from '@/components/app/NotReported'
import { Skeleton } from '@/components/app/States'
import { LockIcon } from '@/components/ui/icons'
import { ACTIVITY_DOT, activityOf } from '@/features/liveflow/appliances'
import {
  GRID_FREQUENCY_RANGE_HZ,
  GRID_VOLTAGE_RANGE_V,
  anySimulated,
  applianceStatus,
  rangeStatus,
  solarShareText,
  type ApplianceRow,
  type NetworkModel,
  type TodayKwh,
  type peakHour,
} from '@/features/energy/flowView'
import {
  BATTERY_STATE_LABEL,
  GRID_STATE_LABEL,
  backupHoursAboveReserve,
  clockAfter,
  formatDuration,
  formatKw,
  formatKwh,
  hoursToFull,
  storedKwh,
} from '@/features/energy/systemView'
import { NOT_REPORTED, NOT_REPORTED_DASH, isReported } from '@/features/energy/reported'
import type { EstimatedFlags } from '@/features/energy/estimated'
import { cn } from '@/lib/cn'

type Peak = ReturnType<typeof peakHour>
/** Today's kWh from the daily summary Overview also reads; undefined while loading, null when there are none. */
type Today = TodayKwh | null | undefined

function Rows({ children }: { children: ReactNode }) {
  return <dl className="mt-4 flex flex-col divide-y divide-line text-[12px]">{children}</dl>
}

function Row({ label, value, tone }: { label: string; value: ReactNode; tone?: 'danger' | 'mute' }) {
  return (
    <div className="flex items-baseline justify-between gap-3 py-2">
      <dt className="text-mute">{label}</dt>
      <dd
        className={cn(
          'shrink-0 text-right font-mono whitespace-nowrap text-ink',
          tone === 'danger' && 'text-danger-ink',
          tone === 'mute' && 'text-mute',
        )}
      >
        {value}
      </dd>
    </div>
  )
}

function Headline({
  value,
  unit,
  caption,
  estimated = false,
}: {
  value: string
  unit?: string
  caption?: ReactNode
  estimated?: boolean
}) {
  return (
    <div>
      <p className="font-mono text-[28px] leading-none tracking-[-0.5px] text-ink">
        {value}
        {unit && <span className="ml-1 text-[13px] text-mute">{unit}</span>}
        <Estimated show={estimated} />
      </p>
      {caption && <p className="mt-2 text-[12px] text-ink-2">{caption}</p>}
    </div>
  )
}

const peakText = (peak: Peak) =>
  peak ? `${peak.label}${peak.endLabel ? `-${peak.endLabel}` : ''} · ${formatKw(peak.kw)}` : 'None yet'

const todayKwh = (today: Today, key: 'solar' | 'home' | 'gridImport' | 'gridExport', estimated = false) =>
  today === undefined ? (
    <Skeleton className="inline-block h-3 w-14" />
  ) : today ? (
    <>
      {formatKwh(today[key])}
      <Estimated show={estimated} />
    </>
  ) : (
    '—'
  )

export function BatteryCard({
  live,
  model,
  profile,
  timeZone,
  now,
  estimated,
}: {
  live: LiveEnergy
  model: NetworkModel
  profile: EnergyProfile | undefined
  timeZone: string
  now: Date
  estimated: EstimatedFlags
}) {
  const flow = model.battery!
  const reservePct = profile?.battery_minimum_soc_percent ?? null
  const capacity = profile?.battery_capacity_kwh ?? 0
  const toFull = hoursToFull(live, profile)
  const backup = backupHoursAboveReserve(live, profile)
  const soc = live.battery.soc_percent
  const soh = live.battery.soh_percent
  const stored = storedKwh(live.battery, capacity)
  // An unreported level is never "at the reserve".
  const atReserve = reservePct !== null && isReported(soc) && soc <= reservePct + 0.5
  const fault = live.battery.fault_code

  let timing: ReactNode = null
  if (flow.state === 'charging' && toFull !== null) {
    timing =
      toFull < 1 / 60 ? (
        'Full'
      ) : (
        <>
          Full in ~{formatDuration(toFull)}
          {toFull < 24 && <> · around {clockAfter(toFull, now, timeZone)}</>}
        </>
      )
  } else if (atReserve) {
    timing = 'At the reserve level. The battery keeps this charge for backup'
  } else if (backup !== null && (flow.state === 'discharging' || model.grid?.state === 'outage')) {
    timing = (
      <>
        Lasts ~{formatDuration(backup)}
        {backup < 24 && <> · until {clockAfter(backup, now, timeZone)}</>}
      </>
    )
  } else if (reservePct !== null && capacity > 0 && stored !== null) {
    // Idle on a grid-powered home: say what is in reserve, not a hypothetical "lasts until".
    const above = Math.max(0, stored - (capacity * reservePct) / 100)
    timing = `Holding ${formatKwh(above)} above the ${Math.round(reservePct)}% reserve`
  }

  return (
    <Card
      title="Battery"
      action={
        fault ? (
          <Badge tone="red">Fault {fault}</Badge>
        ) : (
          <Badge
            tone={flow.state === 'charging' ? 'green' : flow.state === 'discharging' ? 'orange' : 'neutral'}
          >
            {BATTERY_STATE_LABEL[flow.state]}
          </Badge>
        )
      }
    >
      <Headline
        value={isReported(soc) ? `${Math.round(soc)}` : NOT_REPORTED_DASH}
        unit={isReported(soc) ? '% charged' : undefined}
        estimated={isReported(soc) && estimated.batteryLevel}
        caption={
          <>
            {flow.state === 'idle' ? (
              'Idle, not charging or discharging'
            ) : (
              <>
                {BATTERY_STATE_LABEL[flow.state]} · {formatKw(flow.powerKw)}
                <Estimated show={estimated.batteryPower} />
              </>
            )}
            {!isReported(soc) && (
              <span className="mt-0.5 block text-[11px] text-mute">
                Battery level: {NOT_REPORTED.toLowerCase()}
              </span>
            )}
          </>
        }
      />
      {timing && (
        <p className="mt-3 rounded-lg bg-surface-2/60 px-3 py-2 text-[12px] text-ink">
          {timing}
          {flow.state === 'discharging' && !atReserve && reservePct !== null && (
            <span className="mt-0.5 block text-[11px] text-mute">
              If the battery alone ran the home at today&apos;s current use, down to the{' '}
              {Math.round(reservePct)}% reserve.
            </span>
          )}
        </p>
      )}
      <Rows>
        <Row
          label="Stored"
          value={
            stored === null ? (
              <NotReported />
            ) : (
              <>
                {capacity > 0 ? `${formatKwh(stored)} of ${formatKwh(capacity)}` : formatKwh(stored)}
                <Estimated show={estimated.batteryStored} />
              </>
            )
          }
        />
        {reservePct !== null && (
          <Row
            label="Backup reserve"
            value={
              capacity > 0
                ? `${Math.round(reservePct)}% · ${formatKwh((capacity * reservePct) / 100)}`
                : `${Math.round(reservePct)}%`
            }
          />
        )}
        <Row label="Health" value={isReported(soh) ? `${Math.round(soh)}%` : <NotReported />} />
        <Row
          label="Temperature"
          value={
            live.battery.temperature_c !== null
              ? `${live.battery.temperature_c.toFixed(1)} °C`
              : 'Not reported'
          }
          tone={
            live.battery.temperature_c === null
              ? 'mute'
              : live.battery.temperature_c >= 45
                ? 'danger'
                : undefined
          }
        />
        <Row label="Fault" value={fault ? `Code ${fault}` : 'None'} tone={fault ? 'danger' : undefined} />
      </Rows>
    </Card>
  )
}

export function SolarCard({
  model,
  profile,
  solarPercent,
  today,
  peak,
  estimated,
}: {
  model: NetworkModel
  profile: EnergyProfile | undefined
  solarPercent: number | null
  today: Today
  peak: Peak
  estimated: EstimatedFlags
}) {
  return (
    <Card title="Solar">
      <Headline
        value={model.solarKw.toFixed(2)}
        unit="kW now"
        estimated={estimated.solarPower}
        caption={
          model.solarKw === 0
            ? 'Not producing right now'
            : solarPercent !== null
              ? solarShareText(solarPercent, profile!.solar_capacity_kwp)
              : undefined
        }
      />
      <Rows>
        <Row label="Generated today" value={todayKwh(today, 'solar', estimated.solarToday)} />
        {model.curtailedKw > 0 && <Row label="Held back now" value={formatKw(model.curtailedKw)} />}
        <Row
          label="Best hour (avg)"
          value={today === undefined ? <Skeleton className="inline-block h-3 w-20" /> : peakText(peak)}
        />
        {profile && profile.solar_capacity_kwp > 0 && (
          <Row
            label="Array"
            value={`${profile.panel_qty} panels · ${profile.solar_capacity_kwp.toFixed(1)} kWp`}
          />
        )}
        {profile && profile.inverter_capacity_kw > 0 && (
          <Row label="Inverter" value={`${profile.inverter_capacity_kw.toFixed(1)} kW`} />
        )}
      </Rows>
    </Card>
  )
}

const RANGE_NOTE = { low: 'below the 207 V minimum', high: 'above the 253 V maximum' } as const
const FREQUENCY_NOTE = { low: 'below 49.5 Hz', high: 'above 50.5 Hz' } as const

export function GridCard({
  live,
  model,
  today,
  exports,
  estimated,
}: {
  live: LiveEnergy
  model: NetworkModel
  today: Today
  /** False for a "No export" meter: export figures are hidden. */
  exports: boolean
  estimated: EstimatedFlags
}) {
  const grid = model.grid!
  const flowing = grid.state === 'importing' || grid.state === 'exporting'
  const voltage = rangeStatus(live.grid.voltage_v, GRID_VOLTAGE_RANGE_V)
  const frequency = rangeStatus(live.grid.frequency_hz, GRID_FREQUENCY_RANGE_HZ)
  return (
    <Card
      title="Grid"
      action={
        <Badge
          tone={grid.state === 'outage' ? 'red' : grid.state === 'exporting' ? 'green' : 'neutral'}
          dot={grid.state === 'outage'}
        >
          {GRID_STATE_LABEL[grid.state]}
        </Badge>
      }
    >
      <Headline
        value={flowing ? grid.powerKw.toFixed(2) : grid.state === 'idle' ? '0.00' : '—'}
        unit={flowing || grid.state === 'idle' ? 'kW' : undefined}
        estimated={flowing && estimated.gridPower}
        caption={
          grid.state === 'importing'
            ? 'Importing from the grid now'
            : grid.state === 'exporting'
              ? 'Exporting to the grid now'
              : grid.state === 'outage'
                ? 'Grid outage. No supply from the grid'
                : grid.state === 'not_connected'
                  ? 'Not connected to the grid'
                  : 'Nothing flowing to or from the grid'
        }
      />
      <Rows>
        <Row label="Imported today" value={todayKwh(today, 'gridImport', estimated.gridImportToday)} />
        {exports && (
          <Row label="Exported today" value={todayKwh(today, 'gridExport', estimated.gridExportToday)} />
        )}
        <Row
          label="Voltage"
          value={
            live.grid.voltage_v === null
              ? 'Not reported'
              : `${Math.round(live.grid.voltage_v)} V${voltage && voltage !== 'ok' ? ` · ${RANGE_NOTE[voltage]}` : ''}`
          }
          tone={live.grid.voltage_v === null ? 'mute' : voltage && voltage !== 'ok' ? 'danger' : undefined}
        />
        {live.grid.frequency_hz !== null && (
          <Row
            label="Frequency"
            value={`${live.grid.frequency_hz.toFixed(2)} Hz${frequency && frequency !== 'ok' ? ` · ${FREQUENCY_NOTE[frequency]}` : ''}`}
            tone={frequency && frequency !== 'ok' ? 'danger' : undefined}
          />
        )}
      </Rows>
    </Card>
  )
}

export function HomeCard({
  model,
  today,
  peak,
  estimated,
}: {
  model: NetworkModel
  today: Today
  peak: Peak
  estimated: EstimatedFlags
}) {
  return (
    <Card title="Home">
      <Headline
        value={model.homeKw.toFixed(2)}
        unit="kW now"
        caption="Whole-home use right now"
        estimated={estimated.homePower}
      />
      <Rows>
        <Row label="Used today" value={todayKwh(today, 'home', estimated.homeToday)} />
        <Row
          label="Busiest hour (avg)"
          value={today === undefined ? <Skeleton className="inline-block h-3 w-20" /> : peakText(peak)}
        />
        {model.unservedKw > 0 && (
          <Row label="Demand not met" value={formatKw(model.unservedKw)} tone="danger" />
        )}
      </Rows>
    </Card>
  )
}

/** Every appliance of the home with its status. Simulated readings are labelled as such, never shown as measured. */
export const AppliancesCard = memo(function AppliancesCard({
  rows,
  id,
  className,
}: {
  rows: ApplianceRow[]
  /** Anchor for `/app/flow#appliances`; the page focuses the card when opened with it. */
  id?: string
  className?: string
}) {
  const simulated = anySimulated(rows)
  const running = rows.filter((row) => row.state.kind !== 'not_metered' && row.state.running).length
  return (
    <Card
      id={id}
      tabIndex={id ? -1 : undefined}
      className={cn('scroll-mt-20 outline-none focus-visible:ring-2 focus-visible:ring-volta/50', className)}
      title="Your appliances"
      action={
        rows.length > 0 && (
          <span className="flex items-center gap-2">
            <span className="text-[11px] text-mute">
              {running} of {rows.length} on
            </span>
            {simulated && <Badge tone="yellow">Simulated</Badge>}
          </span>
        )
      }
    >
      {!rows.length ? (
        <p className="text-[12px] text-mute">No appliances on this home&apos;s profile yet.</p>
      ) : (
        <>
          {simulated && (
            <p className="mb-2 text-[12px] text-mute">
              This home is fed by the simulator, so these states are simulated, not measured. Commands you confirm
              still change them.
            </p>
          )}
          <ul className="divide-y divide-line" aria-label="Appliance status">
            {rows.map((row) => {
              const activity = activityOf(row)
              const status = applianceStatus(row.state, formatKw)
              return (
                <li key={row.id} className="flex items-center justify-between gap-3 py-2.5 text-[12px]">
                  <span className="flex min-w-0 items-center gap-2 text-ink">
                    {row.critical ? (
                      <LockIcon
                        size={13}
                        className="shrink-0 text-volta-ink"
                        role="img"
                        aria-label="Essential"
                        aria-hidden={false}
                      />
                    ) : (
                      <span className="w-[13px] shrink-0" aria-hidden />
                    )}
                    <span className="truncate">{row.name}</span>
                    <span className="hidden shrink-0 font-mono text-[11px] text-mute sm:inline">
                      {formatKw(row.ratedKw)} rated
                    </span>
                    {row.controllable && !row.critical && (
                      <span className="hidden shrink-0 rounded border border-line px-1.5 text-[10px] text-mute sm:inline">
                        Remote control
                      </span>
                    )}
                  </span>
                  <span
                    className={cn(
                      'flex shrink-0 items-center gap-1.5 font-mono',
                      activity === 'on' ? 'text-success-ink' : 'text-ink-2',
                    )}
                  >
                    <span className={cn('h-2 w-2 rounded-full', ACTIVITY_DOT[activity])} aria-hidden />
                    {status}
                  </span>
                </li>
              )
            })}
          </ul>
          {rows.some((row) => row.critical) && (
            <p className="mt-2 flex items-center gap-1.5 text-[11px] text-mute">
              <LockIcon size={11} className="text-volta-ink" /> Essential. Volta never switches these off
            </p>
          )}
        </>
      )}
    </Card>
  )
})
