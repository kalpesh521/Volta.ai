import { memo, useMemo, type ReactNode } from 'react'
import { Link } from 'react-router'
import type { DailySummary, LiveEnergy } from '@/api/endpoints/energy'
import { errorMessage } from '@/api/errors'
import { useAppSelector } from '@/app/hooks'
import { Badge } from '@/components/app/Badge'
import { SuryaaOrb } from '@/components/app/Brand'
import { Card } from '@/components/app/Card'
import { Estimated } from '@/components/app/Estimated'
import { PageHeader } from '@/components/app/PageHeader'
import { EmptyState, ErrorState, Skeleton } from '@/components/app/States'
import { StatTile } from '@/components/app/StatTile'
import { GroupedBars, type BarGroup } from '@/components/charts/Bars'
import { Button, ButtonLink } from '@/components/ui/Button'
import { BatteryIcon, BellIcon, GridIcon, HomeIcon, ShieldIcon, SunIcon } from '@/components/ui/icons'
import { PendingActionsBanner } from '@/features/actions/components/PendingActions'
import { useNotifications } from '@/features/alerts/queries'
import { selectUser } from '@/features/auth/authSlice'
import { DataSourceChip, ReconnectAlert } from '@/features/connection/DataSource'
import { selfPowered } from '@/features/energy/derive'
import { NO_ESTIMATES, estimatedFlags, isEstimated, type EstimatedFlags } from '@/features/energy/estimated'
import {
  batteryOutlook,
  batteryOutlookText,
  batteryToday,
  buildWeekEnergy,
  gridNetText,
  gridToday,
  homeGreeting,
  kwhNumber,
  selectHealthInput,
  systemHealth,
  todayTimeline,
  type TimelineTone,
  type WeekEnergyDay,
} from '@/features/energy/overviewView'
import {
  FIRST_READING_BODY,
  FIRST_READING_TITLE,
  isAwaitingFirstReading,
  useDailyRange,
  useDailySummary,
  useEnergyProfile,
  useHomeTimeZone,
  useHourly,
  useLiveEnergy,
} from '@/features/energy/queries'
import {
  BATTERY_STATE_LABEL,
  batteryFlow,
  exportsToGrid,
  formatKw,
  formatKwh,
  hasGrid,
  isGridDown,
  systemKind,
  type SystemKind,
} from '@/features/energy/systemView'
import { NOT_REPORTED, isReported } from '@/features/energy/reported'
import { useLiveFreshness } from '@/features/energy/useLiveFreshness'
import { applianceRows } from '@/features/energy/flowView'
import { AppliancesGlance } from '@/features/liveflow/AppliancesGlance'
import { coverageNote, savingsState } from '@/features/energy/weekSeries'
import { useRecommendationAction, useRecommendations } from '@/features/recommendations/queries'
import { cn } from '@/lib/cn'
import { formatInr } from '@/lib/format'

/**
 * Overview answers "how is my day going?" in kWh. Instantaneous kW lives on Live Flow; here it is one line.
 * The page root reads no live data: each card subscribes to the slice it needs, so a reading every second re-renders
 * only the battery tile and the one-line strip, not the charts.
 */

/** The active home's system kind; `null` while the profile loads or if it failed. */
function useSystem() {
  const profile = useEnergyProfile()
  return { profile: profile.data, kind: systemKind(profile.data), status: profile.status }
}

const Line = ({ children, className }: { children: ReactNode; className?: string }) => (
  <span className={cn('block', className)}>{children}</span>
)

// ---------------------------------------------------------------------------------------------------------------
// Header

function HealthBadge({ kind }: { kind: SystemKind | null }) {
  const { data: live } = useLiveEnergy(selectHealthInput)
  const freshness = useLiveFreshness()
  const health = systemHealth({ freshness, live, kind })
  if (!health) return null
  return (
    <Badge tone={health.tone} dot={health.pulse}>
      {health.label}
    </Badge>
  )
}

function Greeting() {
  const user = useAppSelector(selectUser)
  const timeZone = useHomeTimeZone()
  return <>{homeGreeting(user?.name, new Date(), timeZone)}</>
}

// ---------------------------------------------------------------------------------------------------------------
// Right now: one line, the detail is on Live Flow

const selectNow = (live: LiveEnergy) => ({
  solarKw: live.solar.power_kw,
  homeKw: live.load.power_kw,
  solarEstimated: isEstimated(live, 'solar_power_kw'),
  homeEstimated: isEstimated(live, 'home_load_power_kw'),
})

/** Every appliance's status at a glance; the full list is on Live Flow. */
function AppliancesNow() {
  const { profile } = useSystem()
  const { data: live } = useLiveEnergy()
  const rows = useMemo(() => applianceRows(profile, live), [profile, live])
  return <AppliancesGlance rows={rows} />
}

function RightNow() {
  const { data: now, error } = useLiveEnergy(selectNow)
  const freshness = useLiveFreshness()
  const isLive = freshness.state === 'live'
  return (
    <section
      aria-label="Right now"
      className="app-card flex flex-wrap items-center justify-between gap-x-4 gap-y-1.5 px-4 py-3 text-[12px]"
    >
      <p className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
        <span
          className={cn(
            'flex items-center gap-1.5 text-[10px] tracking-[0.08em] uppercase',
            isLive ? 'text-mute' : 'text-accent-ink',
          )}
        >
          <span className={cn('relative flex size-1.5', isLive ? 'text-success-ink' : 'text-volta-ink')} aria-hidden>
            {isLive && <span className="absolute inset-0 animate-ping rounded-full bg-current opacity-60" />}
            <span className="relative size-1.5 rounded-full bg-current" />
          </span>
          {isLive ? 'Right now' : freshness.label}
        </span>
        {now ? (
          <span className="text-ink-2">
            Solar <span className="font-mono text-ink tabular">{formatKw(now.solarKw)}</span>
            <Estimated show={now.solarEstimated} /> · Home{' '}
            <span className="font-mono text-ink tabular">{formatKw(now.homeKw)}</span>
            <Estimated show={now.homeEstimated} />
          </span>
        ) : isAwaitingFirstReading(error) ? (
          <span className="text-ink-2">{FIRST_READING_TITLE}</span>
        ) : (
          <Skeleton className="h-4 w-40" />
        )}
      </p>
      <Link
        to="/app/flow"
        className="shrink-0 text-[12px] font-medium text-accent-ink underline-offset-2 hover:underline"
      >
        Open live flow →
      </Link>
    </section>
  )
}

// ---------------------------------------------------------------------------------------------------------------
// Today tiles

function BatteryTile({ timeZone }: { timeZone: string }) {
  const { profile } = useSystem()
  // The battery tile is the one tile that genuinely changes with every reading.
  const { data: live, isPending, error } = useLiveEnergy()
  const flow = live ? batteryFlow(live) : null
  // null = the inverter does not report the level: a dash, never 0%.
  const soc = live && isReported(live.battery.soc_percent) ? live.battery.soc_percent : null
  const estimated = estimatedFlags(live)
  const outlookText = batteryOutlookText(batteryOutlook(live, profile, new Date(), timeZone))
  return (
    <StatTile
      label="Battery"
      icon={<BatteryIcon />}
      loading={isPending && !error}
      value={soc !== null ? String(Math.round(soc)) : '—'}
      unit={soc !== null ? '%' : undefined}
      badge={<Estimated show={soc !== null && estimated.batteryLevel} />}
      footerTone="muted"
      footer={
        live && flow ? (
          <>
            <Line
              className={
                flow.state === 'discharging'
                  ? 'text-accent-ink'
                  : flow.state === 'charging'
                    ? 'text-success-ink'
                    : undefined
              }
            >
              {flow.state === 'idle' ? (
                'Idle'
              ) : (
                <>
                  {BATTERY_STATE_LABEL[flow.state]} · {formatKw(flow.powerKw)}
                  <Estimated show={estimated.batteryPower} />
                </>
              )}
            </Line>
            {outlookText && <Line>{outlookText}</Line>}
            {soc === null && <Line>Level: {NOT_REPORTED.toLowerCase()}</Line>}
          </>
        ) : isAwaitingFirstReading(error) ? (
          FIRST_READING_TITLE
        ) : (
          'Waiting for live data'
        )
      }
    />
  )
}

const selectGridDown = (live: LiveEnergy) => isGridDown(live)

function GridTile({
  daily,
  exports,
  loading,
  empty,
  estimated,
}: {
  daily: DailySummary | undefined
  exports: boolean
  loading: boolean
  empty: string | null
  estimated: EstimatedFlags
}) {
  const { data: outage } = useLiveEnergy(selectGridDown)
  const grid = gridToday(daily)
  const value = (label: string, kwh: number, isEstimate: boolean) => (
    <div>
      <dt className="text-[10px] text-mute">{label}</dt>
      <dd className="font-mono text-[17px] leading-none font-semibold text-ink tabular sm:text-[20px]">
        {kwhNumber(kwh)}
        <span className="ml-1 block text-[10px] font-normal text-mute sm:inline">kWh</span>
        <Estimated show={isEstimate} />
      </dd>
    </div>
  )
  return (
    <div className="app-card relative flex min-h-[112px] flex-col p-4">
      <div className="flex items-start justify-between gap-3">
        <p className="text-[10px] tracking-[0.08em] text-mute uppercase">Grid today</p>
        <span className="text-ink-2 [&_svg]:size-5">
          <GridIcon />
        </span>
      </div>
      {loading ? (
        <Skeleton className="mt-3 h-7 w-24" />
      ) : grid ? (
        <dl className={cn('mt-2 grid gap-3', exports ? 'grid-cols-2' : 'grid-cols-1')}>
          {value('Imported', grid.importKwh, estimated.gridImportToday)}
          {exports && value('Exported', grid.exportKwh, estimated.gridExportToday)}
        </dl>
      ) : (
        <p className="mt-2 font-mono text-[26px] leading-none font-semibold text-ink">—</p>
      )}
      <p className="mt-auto pt-3 text-[10px] text-mute">
        {grid ? exports && <Line>{gridNetText(grid)}</Line> : !loading && empty && <Line>{empty}</Line>}
        {outage && <Line className="text-danger-ink">Grid outage right now</Line>}
      </p>
    </div>
  )
}

function TodayTiles() {
  const { profile, kind, status: profileStatus } = useSystem()
  const { data: daily, status: dailyStatus } = useDailySummary()
  const homeZone = useHomeTimeZone()
  const timeZone = daily?.timezone || homeZone
  const dailyLoading = dailyStatus === 'pending'
  const withData = daily && daily.reading_count > 0 ? daily : undefined
  const partial = withData?.is_partial ? (coverageNote(withData) ?? 'Partial day') : null
  const savings = savingsState(daily, dailyStatus)
  const share = selfPowered(daily, kind)
  const exports = exportsToGrid(profile)
  // Daily totals are built from the stored readings: a value the inverter does not report is estimated all day.
  const { data: estimated = NO_ESTIMATES } = useLiveEnergy(estimatedFlags)

  if (profileStatus === 'pending') {
    return (
      <div className="grid grid-cols-2 gap-[14px] xl:grid-cols-4">
        {[0, 1, 2, 3].map((i) => (
          <Skeleton key={i} className="h-[112px] w-full rounded-[18px]" />
        ))}
      </div>
    )
  }

  const empty = dailyLoading || withData
    ? null
    : dailyStatus === 'error'
      ? 'Couldn’t load today’s data'
      : daily?.has_data === false
        ? FIRST_READING_TITLE
        : 'No readings stored yet today'

  const solar = (
    <StatTile
      key="solar"
      label="Solar today"
      icon={<SunIcon />}
      loading={dailyLoading}
      value={withData ? kwhNumber(withData.solar_generation_kwh) : '—'}
      unit={withData ? 'kWh' : undefined}
      badge={<Estimated show={!!withData && estimated.solarToday} />}
      footerTone="muted"
      footer={empty ?? (partial ? <Line>Partial · {partial}</Line> : 'Generated since midnight')}
    />
  )

  const home = (
    <StatTile
      key="home"
      label="Home used today"
      icon={<HomeIcon />}
      loading={dailyLoading}
      value={withData ? kwhNumber(withData.home_consumption_kwh) : '—'}
      unit={withData ? 'kWh' : undefined}
      badge={<Estimated show={!!withData && estimated.homeToday} />}
      footerTone="muted"
      footer={
        empty ?? (
          <>
            {share !== null && <Line>{Math.round(share)}% not from the grid</Line>}
            {withData?.peak_load_kw != null && withData.peak_load_kw > 0 && (
              <Line>Highest 15-min demand {formatKw(withData.peak_load_kw)}</Line>
            )}
          </>
        )
      }
    />
  )

  const saved = (
    <StatTile
      key="savings"
      label="Saved today"
      icon={<ShieldIcon />}
      loading={dailyLoading}
      value={savings.kind === 'value' ? formatInr(savings.inr) : savings.kind === 'unavailable' ? savings.text : '—'}
      footerTone={savings.kind === 'value' ? 'green' : 'muted'}
      footer={
        savings.kind === 'value' ? (
          'vs buying it all from the grid'
        ) : savings.kind === 'unavailable' && savings.action === 'tariff' ? (
          <Link to="/app/settings/tariff" className="underline underline-offset-2 hover:text-ink">
            {savings.detail}
          </Link>
        ) : savings.kind === 'unavailable' ? (
          (empty ?? savings.detail)
        ) : undefined
      }
    />
  )

  const batteryDay = batteryToday(daily)
  const batteryUse = (
    <StatTile
      key="battery-today"
      label="Battery today"
      icon={<BatteryIcon />}
      loading={dailyLoading}
      value={batteryDay ? kwhNumber(batteryDay.dischargedKwh) : '—'}
      unit={batteryDay ? 'kWh used' : undefined}
      badge={<Estimated show={!!batteryDay && estimated.batteryUsedToday} />}
      footerTone="muted"
      footer={empty ?? (batteryDay ? `Charged ${formatKwh(batteryDay.chargedKwh)} today` : undefined)}
    />
  )

  const battery = <BatteryTile key="battery" timeZone={timeZone} />
  const grid = (
    <GridTile
      key="grid"
      daily={daily}
      exports={exports}
      loading={dailyLoading}
      empty={empty}
      estimated={estimated}
    />
  )

  const tiles =
    kind === 'off_grid'
      ? [solar, home, battery, batteryUse]
      : kind === 'hybrid'
        ? [solar, home, battery, grid, saved]
        : kind === 'on_grid'
          ? [solar, home, grid, saved]
          : [solar, home]

  return (
    <div className="flex flex-col gap-2">
      <div
        className={cn(
          'stagger grid grid-cols-2 gap-[14px]',
          tiles.length === 5 ? 'sm:grid-cols-3 xl:grid-cols-5' : 'xl:grid-cols-4',
        )}
      >
        {tiles}
      </div>
      {profileStatus === 'error' && (
        <p className="text-[11px] text-mute">
          Couldn’t load your system details, so battery and grid figures are hidden.
        </p>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------------------------------------------
// 7-day chart

const groupState = (day: WeekEnergyDay): BarGroup['state'] =>
  day.state === 'partial'
    ? 'partial'
    : day.state === 'loading'
      ? 'pending'
      : day.kwh === null
        ? 'empty'
        : undefined

const dayLabel = (day: WeekEnergyDay) => (day.isToday ? 'Today' : day.weekday)
const daySub = (day: WeekEnergyDay) => (day.kwh === null ? (day.state === 'error' ? '!' : '–') : undefined)

function LegendSwatch({ className, label }: { className: string; label: string }) {
  return (
    <li className="flex items-center gap-1.5">
      <span aria-hidden className={cn('h-2 w-3 rounded-[2px]', className)} />
      {label}
    </li>
  )
}

const WeekCard = memo(function WeekCard({ kind, exports }: { kind: SystemKind | null; exports: boolean }) {
  const { days, today, isPending, hasData } = useDailyRange(7)
  const week = buildWeekEnergy(days, today)
  const showGrid = hasGrid(kind)
  return (
    <Card title="Last 7 days" action={<Badge>Energy · kWh</Badge>} className="lg:col-span-2">
      {isPending ? (
        <Skeleton className="h-[160px] w-full" />
      ) : !hasData ? (
        <EmptyState icon={<SunIcon />} title={FIRST_READING_TITLE} body={FIRST_READING_BODY} />
      ) : (
        <>
          <ul className="mb-3 flex flex-wrap gap-x-4 gap-y-1 text-[10px] text-ink-2">
            <LegendSwatch className="bg-linear-to-b from-solar to-volta" label="Solar generated" />
            <LegendSwatch className="bg-ink" label="Home used" />
          </ul>
          <GroupedBars
            ariaLabel="Solar generated and home used per day for the last 7 days"
            height={140}
            maxValue={week.maxEnergyKwh}
            series={[
              { key: 'solar', label: 'Solar generated', gradient: true },
              { key: 'home', label: 'Home used', fillClass: 'fill-ink' },
            ]}
            data={week.days.map((day) => ({
              label: dayLabel(day),
              values: [day.kwh, day.homeKwh],
              state: groupState(day),
              title: day.energyDescription,
              emphasize: day.isToday,
              sublabel: daySub(day),
            }))}
          />
          {showGrid && (
            <div className="mt-5 border-t border-line pt-4">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <p className="text-[12px] font-medium text-ink">Grid</p>
                <ul className="flex flex-wrap gap-x-4 gap-y-1 text-[10px] text-ink-2">
                  <LegendSwatch className="bg-steel" label="Imported" />
                  {exports && <LegendSwatch className="bg-success" label="Exported" />}
                </ul>
              </div>
              <GroupedBars
                ariaLabel={
                  exports
                    ? 'Energy imported from and exported to the grid per day for the last 7 days'
                    : 'Energy imported from the grid per day for the last 7 days'
                }
                height={80}
                maxValue={exports ? week.maxGridKwh : Math.max(0, ...week.days.map((d) => d.importKwh ?? 0))}
                series={
                  exports
                    ? [
                        { key: 'import', label: 'Imported', fillClass: 'fill-steel' },
                        { key: 'export', label: 'Exported', fillClass: 'fill-success' },
                      ]
                    : [{ key: 'import', label: 'Imported', fillClass: 'fill-steel' }]
                }
                data={week.days.map((day) => ({
                  label: dayLabel(day),
                  values: exports ? [day.importKwh, day.exportKwh] : [day.importKwh],
                  state: groupState(day),
                  title: day.gridDescription,
                  emphasize: day.isToday,
                  sublabel: daySub(day),
                }))}
              />
            </div>
          )}
        </>
      )}
      {(week.hasPartial || week.hasNoData) && !isPending && hasData && (
        <ul className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-[10px] text-mute">
          {week.hasPartial && (
            <LegendSwatch className="border border-dashed border-volta bg-solar/40" label="Partial day" />
          )}
          {week.hasNoData && <LegendSwatch className="border border-dashed border-mute" label="No data" />}
        </ul>
      )}
      {week.helper && hasData && <p className="mt-2 text-[11px] text-ink-2">{week.helper}</p>}
    </Card>
  )
})

// ---------------------------------------------------------------------------------------------------------------
// Recommendation

const sentence = (text: string) => (text ? text.charAt(0).toUpperCase() + text.slice(1) : text)

function RecommendCard() {
  const { data, isPending, isError, error, refetch } = useRecommendations()
  const act = useRecommendationAction()
  const top = data?.[0]
  const more = (data?.length ?? 0) - 1
  return (
    <Card
      title="Suryaa recommends"
      action={
        <Link to="/app/recommendations" className="text-[11px] text-ink-2 hover:text-ink">
          {more > 0 ? `View all (${more + 1}) →` : 'View all →'}
        </Link>
      }
    >
      <div className="flex h-full flex-col">
        {isPending ? (
          <Skeleton className="h-28 w-full" />
        ) : isError ? (
          <ErrorState message={errorMessage(error)} onRetry={() => void refetch()} />
        ) : !top ? (
          <EmptyState
            icon={<ShieldIcon />}
            title="All caught up"
            body="No recommendations right now. Suryaa will suggest something when it can save you money or energy."
          />
        ) : (
          <div>
            <div className="flex items-start gap-3">
              <SuryaaOrb size={36} />
              <p className="min-w-0 text-[15px] font-semibold text-ink">{top.title}</p>
            </div>
            {top.body && <p className="mt-2 text-[12px] leading-relaxed text-ink-2">{top.body}</p>}
            {(top.impact.savings_inr != null || top.impact.energy_kwh != null) && (
              <p className="mt-3 flex flex-wrap items-baseline gap-x-2 text-[12px]">
                {top.impact.savings_inr != null && (
                  <span className="font-mono text-[16px] font-semibold text-success-ink">
                    Save ~{formatInr(top.impact.savings_inr)}
                  </span>
                )}
                {top.impact.energy_kwh != null && (
                  <span className="font-mono text-ink">~{formatKwh(top.impact.energy_kwh)}</span>
                )}
                {top.impact.unverified && <span className="text-[10px] text-mute">estimate</span>}
              </p>
            )}
            {top.impact.basis && (
              <p className="mt-1 text-[10px] text-mute">Based on {top.impact.basis.replace(/\.$/, '')}.</p>
            )}
            <div className="mt-4 flex gap-2">
              {/* "Done" records that the owner acted on it; Volta itself does not switch anything here. */}
              <Button
                size="xs"
                variant="subtle"
                disabled={act.isPending}
                onClick={() => act.mutate({ id: top.id, action: 'acted' })}
              >
                Done
              </Button>
              <Button
                size="xs"
                variant="ghost"
                disabled={act.isPending}
                onClick={() => act.mutate({ id: top.id, action: 'dismiss' })}
              >
                Dismiss
              </Button>
            </div>
            {act.isError && (
              <p role="alert" className="mt-2 text-[11px] text-danger-ink">
                {sentence(errorMessage(act.error))}
              </p>
            )}
          </div>
        )}
        <ButtonLink
          href="/app/suryaa"
          size="sm"
          className="mt-auto h-10 w-full rounded-[9px]"
          icon={<span aria-hidden>→</span>}
        >
          Ask Suryaa
        </ButtonLink>
      </div>
    </Card>
  )
}

// ---------------------------------------------------------------------------------------------------------------
// Today at a glance

const toneDot: Record<TimelineTone, string> = {
  solar: 'bg-solar',
  battery: 'bg-volta',
  grid: 'bg-silver',
  home: 'bg-ink',
  gap: 'border border-dashed border-mute bg-transparent',
  alert: 'bg-danger',
}

const TimelineCard = memo(function TimelineCard({ kind }: { kind: SystemKind | null }) {
  const { data: hourly, isPending, isError, error, refetch } = useHourly()
  const { data: notifications } = useNotifications()
  const events = todayTimeline({ hourly, kind, now: new Date(), notifications: notifications ?? [] })
  const hasReadings = !!hourly?.buckets.some((b) => b.reading_count > 0)
  return (
    <Card
      title="Today at a glance"
      action={
        <Link to="/app/alerts" className="text-[11px] text-ink-2 hover:text-ink">
          Activity log
        </Link>
      }
    >
      {isPending ? (
        <Skeleton className="h-24 w-full" />
      ) : isError ? (
        <ErrorState message={errorMessage(error)} onRetry={() => void refetch()} />
      ) : !events.length ? (
        <EmptyState
          icon={<BellIcon />}
          title={
            hourly?.has_data === false
              ? FIRST_READING_TITLE
              : hasReadings
                ? 'Nothing notable yet today'
                : 'Waiting for today’s first readings'
          }
          body={
            hasReadings
              ? 'Solar start, the best solar hour and battery or grid changes appear here as the day goes on.'
              : 'Events appear here once Volta stores readings for today.'
          }
        />
      ) : (
        <ol className="relative flex flex-col gap-3.5">
          {events.map((event) => (
            <li key={`${event.at}-${event.title}`} className="flex items-start gap-3">
              <span className="w-[42px] shrink-0 pt-px font-mono text-[11px] text-ink-2 tabular">
                {event.time}
              </span>
              <span aria-hidden className={cn('mt-1 size-2 shrink-0 rounded-full', toneDot[event.tone])} />
              <div className="min-w-0">
                <p className="text-[13px] font-medium text-ink">{event.title}</p>
                {event.detail && <p className="text-[11px] break-words text-mute">{event.detail}</p>}
              </div>
            </li>
          ))}
        </ol>
      )}
      {hourly && hasReadings && (
        <p className="mt-4 text-[10px] text-mute">Times are hour blocks on your home’s clock.</p>
      )}
    </Card>
  )
})

// ---------------------------------------------------------------------------------------------------------------

export default function OverviewPage() {
  const { profile, kind } = useSystem()
  return (
    <>
      <PageHeader
        title={<Greeting />}
        subtitle="Here’s how your day is going: energy so far today and over the last week."
        actions={
          <>
            <DataSourceChip />
            <HealthBadge kind={kind} />
          </>
        }
      />
      <ReconnectAlert />
      <div className="flex flex-col gap-[14px]">
        <PendingActionsBanner />
        <RightNow />
        <AppliancesNow />
        <TodayTiles />
        <div className="stagger grid gap-[14px] lg:grid-cols-3">
          <WeekCard kind={kind} exports={exportsToGrid(profile)} />
          <RecommendCard />
        </div>
        <TimelineCard kind={kind} />
      </div>
    </>
  )
}
