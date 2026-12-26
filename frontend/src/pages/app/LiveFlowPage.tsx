import { useEffect, useMemo, useState } from 'react'
import { useLocation } from 'react-router'
import { errorMessage } from '@/api/errors'
import { Badge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { PageHeader } from '@/components/app/PageHeader'
import { EmptyState, ErrorState, Skeleton } from '@/components/app/States'
import {
  applianceRows,
  buildPowerCurve,
  flowHealth,
  networkModel,
  peakHour,
  powerBalance,
  solarPercentOfCapacity,
  todayFromDaily,
} from '@/features/energy/flowView'
import {
  FIRST_READING_BODY,
  FIRST_READING_TITLE,
  isAwaitingFirstReading,
  useDailySummary,
  useEnergyProfile,
  useHomeTimeZone,
  useHourly,
  useLiveEnergy,
} from '@/features/energy/queries'
import { FLOWS_ESTIMATED_TEXT, estimatedFlags } from '@/features/energy/estimated'
import { SYSTEM_KIND_LABEL, exportsToGrid, systemKind } from '@/features/energy/systemView'
import { useLiveFreshness } from '@/features/energy/useLiveFreshness'
import { DataSourceChip, ReconnectAlert } from '@/features/connection/DataSource'
import { APPLIANCES_ANCHOR } from '@/features/liveflow/appliances'
import { AppliancesCard, BatteryCard, GridCard, HomeCard, SolarCard } from '@/features/liveflow/DetailCards'
import { EnergyNetwork } from '@/features/liveflow/EnergyNetwork'
import { PowerCurve } from '@/features/liveflow/PowerCurve'

/**
 * Live Flow answers "what is happening right now, and where is power going?" — instantaneous kW, the detail only this
 * screen has (battery timing, solar vs. array size, grid voltage) and today's power curve. Overview owns the kWh story;
 * every "today" kWh here comes from the same daily summary Overview shows, so the screens never disagree.
 */

function useNow(intervalMs = 30_000) {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), intervalMs)
    return () => window.clearInterval(id)
  }, [intervalMs])
  return now
}

export default function LiveFlowPage() {
  const now = useNow()
  const timeZone = useHomeTimeZone()
  const freshness = useLiveFreshness()
  const { data: live, isPending: livePending, error: liveError, refetch } = useLiveEnergy()
  const { data: profile, isPending: profilePending, isError: profileFailed } = useEnergyProfile()
  const { data: hourly, isPending: hourlyPending } = useHourly()
  const { data: daily, isPending: dailyPending } = useDailySummary()

  // A failed profile leaves the kind unknown: battery and grid are hidden behind a notice, never guessed.
  const kind = systemKind(profile)
  const model = useMemo(() => (live ? networkModel(live, kind) : null), [live, kind])
  const estimated = useMemo(() => estimatedFlags(live), [live])
  const points = useMemo(() => buildPowerCurve(hourly, now), [hourly, now])
  const today = dailyPending ? undefined : todayFromDaily(daily)
  const ratedKw = Math.max(profile?.inverter_capacity_kw ?? 0, profile?.solar_capacity_kwp ?? 0, 3)
  const showBattery = !!model?.battery
  const showGrid = !!model?.grid
  const appliances = useMemo(() => applianceRows(profile, live), [profile, live])
  const showAppliances = appliances.length > 0
  useFocusAnchor(APPLIANCES_ANCHOR, showAppliances)
  const health = live && model ? flowHealth(freshness, powerBalance(live, kind), model.unservedKw) : null

  const header = (
    <>
      <PageHeader
        title="Live energy flow"
        subtitle="What is happening right now, and where your power is going."
        actions={
          live && (
            <>
              <DataSourceChip />
              {kind && <Badge tone="neutral">{SYSTEM_KIND_LABEL[kind]} system</Badge>}
              {health && (
                <Badge tone={health.tone} dot={health.tone === 'green'}>
                  {health.label}
                </Badge>
              )}
            </>
          )
        }
      />
      <ReconnectAlert />
    </>
  )

  if (liveError && !live) {
    return (
      <>
        {header}
        <Card>
          {isAwaitingFirstReading(liveError) ? (
            <EmptyState title={FIRST_READING_TITLE} body={FIRST_READING_BODY} />
          ) : (
            <ErrorState message={errorMessage(liveError)} onRetry={() => void refetch()} />
          )}
        </Card>
      </>
    )
  }

  const waiting = livePending || profilePending || !live || !model
  const solarPercent = live ? solarPercentOfCapacity(live, profile) : null
  const detailCount = 2 + (showBattery ? 1 : 0) + (showGrid ? 1 : 0)
  const old = freshness.state === 'stale' || freshness.state === 'offline'

  return (
    <>
      {header}
      <div className="flex flex-col gap-[14px]">
        {/* The appliances sit beside the network (under it on small screens): what each device is doing is part of
            "what is happening now", not a footnote below the curve. */}
        <div className={showAppliances ? 'grid gap-[14px] lg:grid-cols-3' : 'flex flex-col'}>
          <Card title="Your energy network" className={showAppliances ? 'lg:col-span-2' : undefined}>
            {waiting ? (
              <Skeleton className="mx-auto h-[300px] w-full max-w-[520px]" />
            ) : (
              <div className="flex flex-col gap-2">
                {old && (
                  <p role="status" className="rounded-lg bg-volta/10 px-3 py-2 text-[12px] text-accent-ink">
                    {freshness.description}. These values may no longer be current.
                  </p>
                )}
                {profileFailed && (
                  <p role="status" className="rounded-lg bg-surface-2/60 px-3 py-2 text-[12px] text-ink-2">
                    Couldn’t load your system details, so the battery and grid are hidden.
                  </p>
                )}
                <EnergyNetwork
                  model={model}
                  socPercent={showBattery ? live.battery.soc_percent : null}
                  reservePercent={showBattery ? (profile?.battery_minimum_soc_percent ?? null) : null}
                  solarPercent={solarPercent}
                  ratedKw={ratedKw}
                />
                {/* Flows are always worked out for a connected inverter: one note, not a tag on every arrow. */}
                {estimated.flows && (
                  <p className="text-center text-[11px] text-mute">{FLOWS_ESTIMATED_TEXT}.</p>
                )}
                {model.grid?.state === 'outage' && (
                  <p role="status" className="text-center text-[12px] text-danger-ink">
                    Grid outage. No power is coming from the grid
                    {showBattery
                      ? '; your home runs on solar and the battery'
                      : '; an on-grid inverter shuts down for safety, so there is no backup'}
                    .
                  </p>
                )}
              </div>
            )}
          </Card>
          {showAppliances && <AppliancesCard id={APPLIANCES_ANCHOR} rows={appliances} />}
        </div>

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
              <BatteryCard
                live={live}
                model={model}
                profile={profile}
                timeZone={timeZone}
                now={now}
                estimated={estimated}
              />
            )}
            <SolarCard
              model={model}
              profile={profile}
              solarPercent={solarPercent}
              today={today}
              peak={peakHour(points, 'solar')}
              estimated={estimated}
            />
            {model.grid && (
              <GridCard
                live={live}
                model={model}
                today={today}
                exports={exportsToGrid(profile)}
                estimated={estimated}
              />
            )}
            <HomeCard model={model} today={today} peak={peakHour(points, 'home')} estimated={estimated} />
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
              title={hourly?.has_data === false ? FIRST_READING_TITLE : 'No readings yet today'}
              body="The curve fills in hour by hour as Volta receives readings from your system."
            />
          ) : (
            <PowerCurve points={points} showBattery={showBattery} showGrid={showGrid} />
          )}
        </Card>
      </div>
    </>
  )
}

/**
 * React Router does not scroll to `#hash` targets. Once the target is rendered (`ready`), scroll it into view and
 * focus it, so a link like "All appliances →" lands on the card for keyboard and screen-reader users too.
 */
function useFocusAnchor(anchor: string, ready: boolean) {
  const { hash } = useLocation()
  useEffect(() => {
    if (!ready || hash !== `#${anchor}`) return
    const target = document.getElementById(anchor)
    if (!target) return
    const smooth = !window.matchMedia('(prefers-reduced-motion: reduce)').matches
    target.scrollIntoView({ behavior: smooth ? 'smooth' : 'auto', block: 'start' })
    target.focus({ preventScroll: true })
  }, [anchor, hash, ready])
}
