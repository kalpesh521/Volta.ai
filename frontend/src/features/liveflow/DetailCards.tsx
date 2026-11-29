import type { ReactNode } from 'react'
import type { EnergyProfile, LiveEnergy } from '@/api/endpoints/energy'
import { Badge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { Skeleton } from '@/components/app/States'
import { LockIcon } from '@/components/ui/icons'
import type { ApplianceRow, CurveValues, NetworkModel, peakHour } from '@/features/energy/flowView'
import {
  BATTERY_STATE_LABEL,
  GRID_STATE_LABEL,
  backupHoursAboveReserve,
  clockAfter,
  formatDuration,
  formatKw,
  formatKwh,
  hoursToFull,
} from '@/features/energy/systemView'
import { cn } from '@/lib/cn'

type Peak = ReturnType<typeof peakHour>
type Today = (CurveValues & { readingCount: number }) | null | undefined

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
          tone === 'danger' && 'text-danger',
          tone === 'mute' && 'text-mute',
        )}
      >
        {value}
      </dd>
    </div>
  )
}

function Headline({ value, unit, caption }: { value: string; unit?: string; caption?: ReactNode }) {
  return (
    <div>
      <p className="font-mono text-[28px] leading-none tracking-[-0.5px] text-ink">
        {value}
        {unit && <span className="ml-1 text-[13px] text-mute">{unit}</span>}
      </p>
      {caption && <p className="mt-2 text-[12px] text-ink-2">{caption}</p>}
    </div>
  )
}

const peakText = (peak: Peak) =>
  peak ? `${peak.label}${peak.endLabel ? `–${peak.endLabel}` : ''} · ${formatKw(peak.kw)}` : 'None yet'

const todayKwh = (today: Today, key: keyof CurveValues) =>
  today === undefined ? <Skeleton className="inline-block h-3 w-14" /> : today ? formatKwh(today[key]) : '—'

export function BatteryCard({
  live,
  model,
  profile,
  timeZone,
  now,
}: {
  live: LiveEnergy
  model: NetworkModel
  profile: EnergyProfile | undefined
  timeZone: string
  now: Date
}) {
  const flow = model.battery!
  const reservePct = profile?.battery_minimum_soc_percent ?? null
  const capacity = profile?.battery_capacity_kwh ?? 0
  const toFull = hoursToFull(live, profile)
  const backup = backupHoursAboveReserve(live, profile)
  const atReserve = reservePct !== null && live.battery.soc_percent <= reservePct + 0.5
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
    timing = 'At the reserve level — the battery keeps this charge for backup'
  } else if (backup !== null) {
    timing = (
      <>
        Lasts ~{formatDuration(backup)}
        {backup < 24 && <> · until {clockAfter(backup, now, timeZone)}</>}
      </>
    )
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
        value={`${Math.round(live.battery.soc_percent)}`}
        unit="% charged"
        caption={
          flow.state === 'idle'
            ? 'Idle — not charging or discharging'
            : `${BATTERY_STATE_LABEL[flow.state]} · ${formatKw(flow.powerKw)}`
        }
      />
      {timing && (
        <p className="mt-3 rounded-lg bg-surface-2/60 px-3 py-2 text-[12px] text-ink">
          {timing}
          {flow.state !== 'charging' && !atReserve && reservePct !== null && (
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
            capacity > 0
              ? `${formatKwh(live.battery.energy_available_kwh)} of ${formatKwh(capacity)}`
              : formatKwh(live.battery.energy_available_kwh)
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
        <Row label="Health" value={`${Math.round(live.battery.soh_percent)}%`} />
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
}: {
  model: NetworkModel
  profile: EnergyProfile | undefined
  solarPercent: number | null
  today: Today
  peak: Peak
}) {
  return (
    <Card title="Solar">
      <Headline
        value={model.solarKw.toFixed(2)}
        unit="kW now"
        caption={
          model.solarKw === 0
            ? 'Not producing right now'
            : solarPercent !== null
              ? `${Math.round(solarPercent)}% of your ${profile!.solar_capacity_kwp.toFixed(1)} kWp array`
              : undefined
        }
      />
      <Rows>
        <Row label="Generated today" value={todayKwh(today, 'solar')} />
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

export function GridCard({ live, model, today }: { live: LiveEnergy; model: NetworkModel; today: Today }) {
  const grid = model.grid!
  const flowing = grid.state === 'importing' || grid.state === 'exporting'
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
        caption={
          grid.state === 'importing'
            ? 'Importing from the grid now'
            : grid.state === 'exporting'
              ? 'Exporting to the grid now'
              : grid.state === 'outage'
                ? 'Grid outage — no supply from the grid'
                : grid.state === 'not_connected'
                  ? 'Not connected to the grid'
                  : 'Nothing flowing to or from the grid'
        }
      />
      <Rows>
        <Row label="Imported today" value={todayKwh(today, 'gridImport')} />
        <Row label="Exported today" value={todayKwh(today, 'gridExport')} />
        <Row
          label="Voltage"
          value={live.grid.voltage_v !== null ? `${Math.round(live.grid.voltage_v)} V` : 'Not reported'}
          tone={live.grid.voltage_v === null ? 'mute' : undefined}
        />
        {live.grid.frequency_hz !== null && (
          <Row label="Frequency" value={`${live.grid.frequency_hz.toFixed(2)} Hz`} />
        )}
      </Rows>
    </Card>
  )
}

export function HomeCard({ model, today, peak }: { model: NetworkModel; today: Today; peak: Peak }) {
  return (
    <Card title="Home">
      <Headline value={model.homeKw.toFixed(2)} unit="kW now" caption="Whole-home use right now" />
      <Rows>
        <Row label="Used today" value={todayKwh(today, 'home')} />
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

export function AppliancesCard({ rows }: { rows: ApplianceRow[] }) {
  const anyMetered = rows.some((row) => row.state.kind === 'metered')
  return (
    <Card title="Your appliances">
      {!rows.length ? (
        <p className="text-[12px] text-mute">No appliances on this home's profile yet.</p>
      ) : (
        <>
          {!anyMetered && (
            <p className="mb-2 text-[12px] text-mute">
              Volta measures your whole home, not each appliance, so we can&apos;t tell which ones are
              running.
            </p>
          )}
          <ul className="divide-y divide-line">
            {rows.map((row) => (
              <li key={row.id} className="flex items-center justify-between gap-3 py-2.5 text-[12px]">
                <span className="flex min-w-0 items-center gap-2 text-ink">
                  {row.critical ? (
                    <LockIcon
                      size={13}
                      className="shrink-0 text-volta"
                      role="img"
                      aria-label="Essential"
                      aria-hidden={false}
                    />
                  ) : (
                    <span className="w-[13px] shrink-0" aria-hidden />
                  )}
                  <span className="truncate">{row.name}</span>
                  <span className="shrink-0 font-mono text-[11px] text-mute">
                    {formatKw(row.ratedKw)} rated
                  </span>
                </span>
                <span className="shrink-0 font-mono text-ink-2">
                  {row.state.kind === 'not_metered'
                    ? 'Not metered'
                    : row.state.running
                      ? `On · ${formatKw(row.state.kw)}`
                      : 'Off'}
                </span>
              </li>
            ))}
          </ul>
          {rows.some((row) => row.critical) && (
            <p className="mt-2 flex items-center gap-1.5 text-[11px] text-mute">
              <LockIcon size={11} className="text-volta" /> Essential — Volta never switches these off
            </p>
          )}
        </>
      )}
    </Card>
  )
}
