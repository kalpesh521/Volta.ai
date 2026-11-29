import { useEffect, useMemo, useState } from 'react'
import { errorMessage } from '@/api/errors'
import { Badge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { PageHeader } from '@/components/app/PageHeader'
import { EmptyState, ErrorState, Skeleton } from '@/components/app/States'
import {
  applianceRows,
  buildPowerCurve,
  describeNetworkParts,
  isStale,
  networkModel,
  peakHour,
  powerBalance,
  solarPercentOfCapacity,
  todayTotals,
  type NetworkPart,
  type PowerBalance,
} from '@/features/energy/flowView'
import { useEnergyProfile, useHomeTimeZone, useHourly, useLiveEnergy } from '@/features/energy/queries'
import { SYSTEM_KIND_LABEL, formatKw, hasBattery, hasGrid, systemKind } from '@/features/energy/systemView'
import { AppliancesCard, BatteryCard, GridCard, HomeCard, SolarCard } from '@/features/liveflow/DetailCards'
import { EnergyNetwork } from '@/features/liveflow/EnergyNetwork'
import { PowerCurve } from '@/features/liveflow/PowerCurve'

/**
 * Live Flow answers "what is happening right now, and where is power going?" — instantaneous kW, the detail only this
 * screen has (battery timing, solar vs. array size, grid voltage) and today's power curve. Overview owns the kWh story.
 *
 * The old "Today replay" toggle re-drew the live diagram from hourly kWh, which suggested an hour's average was a
 * moment's flow. It is replaced by the power curve below, whose hour scrubber shows each hour's averages honestly.
 */

const PART_DOT: Record<NetworkPart, string> = {
  solar: 'bg-solar',
  home: 'bg-ink',
  battery: 'bg-volta',
  grid: 'bg-steel dark:bg-silver',
  unserved: 'bg-danger',
}

function useNow(intervalMs = 30_000) {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), intervalMs)
    return () => window.clearInterval(id)
  }, [intervalMs])
  return now
}

function BalanceCard({ balance, unservedKw }: { balance: PowerBalance; unservedKw: number }) {
  const side = (title: string, rows: PowerBalance['sources'], total: number) => (
    <div className="min-w-0 flex-1">
      <p className="text-[10px] tracking-[0.08em] text-mute uppercase">{title}</p>
      <dl className="mt-2 flex flex-col gap-1.5 text-[12px]">
        {rows.map((row) => (
          <div key={row.label} className="flex justify-between gap-3">
            <dt className="text-ink-2">{row.label}</dt>
            <dd className="font-mono text-ink">{formatKw(row.kw)}</dd>
          </div>
        ))}
        <div className="mt-1 flex justify-between gap-3 border-t border-line pt-1.5">
          <dt className="font-medium text-ink">Total</dt>
          <dd className="font-mono font-medium text-ink">{formatKw(total)}</dd>
        </div>
      </dl>
    </div>
  )
  return (
    <Card
      title="Power balance"
      action={
        <Badge tone={balance.balanced ? 'green' : 'orange'}>
          {balance.balanced ? 'Adds up' : `Off by ${formatKw(Math.abs(balance.differenceKw))}`}
        </Badge>
      }
    >
      <p className="mb-3 text-[12px] text-mute">
        Every kilowatt coming in should be going somewhere right now.
      </p>
      <div className="flex flex-col gap-4 sm:flex-row sm:gap-6">
        {side('Coming in', balance.sources, balance.sourcesKw)}
        {side('Going out', balance.uses, balance.usesKw)}
      </div>
      {!balance.balanced && (
        <p className="mt-3 text-[11px] text-mute">
          {unservedKw > 0
            ? `${formatKw(unservedKw)} of demand could not be supplied.`
            : 'Small differences come from sensor timing; a large one can mean a sensor needs checking.'}
        </p>
      )}
    </Card>
  )
}

export default function LiveFlowPage() {
  const now = useNow()
  const timeZone = useHomeTimeZone()
  const { data: live, isPending: livePending, error: liveError, refetch } = useLiveEnergy()
  const { data: profile, isPending: profilePending } = useEnergyProfile()
  const { data: hourly, isPending: hourlyPending } = useHourly()

  const kind = systemKind(profile)
  const model = useMemo(() => (live ? networkModel(live, kind) : null), [live, kind])
  const points = useMemo(() => buildPowerCurve(hourly, now), [hourly, now])
  const today = hourlyPending ? undefined : todayTotals(hourly)
  const stale = live ? isStale(live.timestamp, now) : false
  const ratedKw = Math.max(profile?.inverter_capacity_kw ?? 0, profile?.solar_capacity_kwp ?? 0, 3)
  const showBattery = kind === null ? true : hasBattery(kind)
  const showGrid = kind === null ? true : hasGrid(kind)
  const updatedAt = live
    ? new Date(live.timestamp).toLocaleTimeString('en-GB', {
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
        timeZone,
      })
    : null

  const header = (
    <PageHeader
      title="Live energy flow"
      subtitle="What is happening right now, and where your power is going."
      actions={live && <>{kind && <Badge tone="neutral">{SYSTEM_KIND_LABEL[kind]} system</Badge>}</>}
    />
  )

  if (liveError && !live) {
    return (
      <>
        {header}
        <Card>
          <ErrorState message={errorMessage(liveError)} onRetry={() => void refetch()} />
        </Card>
      </>
    )
  }

  const waiting = livePending || profilePending || !live || !model
  const solarPercent = live ? solarPercentOfCapacity(live, profile) : null
  const detailCount = 2 + (showBattery ? 1 : 0) + (showGrid ? 1 : 0)

  return (
    <>
      {header}
      <div className="flex flex-col gap-[14px]">
        <Card title="Your energy network">
          {waiting ? (
            <Skeleton className="mx-auto h-[300px] w-full max-w-[520px]" />
          ) : (
            <div className="flex flex-col gap-2">
              {stale && (
                <p role="status" className="rounded-lg bg-volta/10 px-3 py-2 text-[12px] text-accent-ink">
                  No new reading since {updatedAt} — these values may no longer be current.
                </p>
              )}
              <div className="grid items-center gap-4 lg:grid-cols-[minmax(0,1fr)_280px]">
                <EnergyNetwork
                  model={model}
                  socPercent={showBattery ? live.battery.soc_percent : null}
                  reservePercent={showBattery ? (profile?.battery_minimum_soc_percent ?? null) : null}
                  solarPercent={solarPercent}
                  ratedKw={ratedKw}
                />
                <div className="rounded-xl border border-line bg-surface-2/40 p-4">
                  <h3 className="text-[10px] tracking-[0.08em] text-mute uppercase">Right now</h3>
                  <ul className="mt-3 flex flex-col gap-2.5 text-[13px] text-ink">
                    {describeNetworkParts(model).map((line) => (
                      <li key={line.part} className="flex items-start gap-2.5">
                        <span
                          aria-hidden
                          className={`mt-[5px] size-2 shrink-0 rounded-full ${PART_DOT[line.part]}`}
                        />
                        {line.text}
                      </li>
                    ))}
                  </ul>
                </div>
              </div>
              {model.grid?.state === 'outage' && (
                <p role="status" className="text-center text-[12px] text-danger">
                  Grid outage — no power is coming from the grid
                  {showBattery ? '; your home runs on solar and the battery' : ''}.
                </p>
              )}
            </div>
          )}
        </Card>

        {waiting ? (
          <div className="grid gap-[14px] sm:grid-cols-2 xl:grid-cols-4">
            {[0, 1, 2, 3].map((i) => (
              <Skeleton key={i} className="h-[260px] w-full rounded-2xl" />
            ))}
          </div>
        ) : (
          <div
            className={
              detailCount === 4
                ? 'grid gap-[14px] sm:grid-cols-2 xl:grid-cols-4'
                : 'grid gap-[14px] sm:grid-cols-2 xl:grid-cols-3'
            }
          >
            {model.battery && (
              <BatteryCard live={live} model={model} profile={profile} timeZone={timeZone} now={now} />
            )}
            <SolarCard
              model={model}
              profile={profile}
              solarPercent={solarPercent}
              today={today}
              peak={peakHour(points, 'solar')}
            />
            {model.grid && <GridCard live={live} model={model} today={today} />}
            <HomeCard model={model} today={today} peak={peakHour(points, 'home')} />
          </div>
        )}

        <Card
          title="Today's power curve"
          action={<span className="text-[11px] text-mute">kW, hourly average</span>}
        >
          {hourlyPending ? (
            <Skeleton className="h-[260px] w-full" />
          ) : !points.some((p) => p.kw) ? (
            <EmptyState
              title="No readings yet today"
              body="The curve fills in hour by hour as Volta receives readings from your system."
            />
          ) : (
            <PowerCurve points={points} showBattery={showBattery} showGrid={showGrid} />
          )}
        </Card>

        <div className="grid gap-[14px] lg:grid-cols-2">
          {live && model ? (
            <BalanceCard balance={powerBalance(live, kind)} unservedKw={model.unservedKw} />
          ) : (
            <Skeleton className="h-[200px] w-full rounded-2xl" />
          )}
          {profilePending ? (
            <Skeleton className="h-[200px] w-full rounded-2xl" />
          ) : (
            <AppliancesCard rows={applianceRows(profile, live)} />
          )}
        </div>
      </div>
    </>
  )
}
