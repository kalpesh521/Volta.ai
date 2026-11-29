import type { ReactNode } from 'react'
import { Link } from 'react-router'
import type { DailySummary, EnergyProfile, LiveEnergy } from '@/api/endpoints/energy'
import { errorMessage } from '@/api/errors'
import { useAppSelector } from '@/app/hooks'
import { Badge } from '@/components/app/Badge'
import { SuryaaOrb } from '@/components/app/Brand'
import { Card } from '@/components/app/Card'
import { PageHeader } from '@/components/app/PageHeader'
import { EmptyState, ErrorState, Skeleton } from '@/components/app/States'
import { StatTile } from '@/components/app/StatTile'
import { GroupedBars, type BarGroup } from '@/components/charts/Bars'
import { Button, ButtonLink } from '@/components/ui/Button'
import { BatteryIcon, BellIcon, GridIcon, HomeIcon, ShieldIcon, SunIcon } from '@/components/ui/icons'
import { useNotifications } from '@/features/alerts/queries'
import { selectUser } from '@/features/auth/authSlice'
import {
  batteryOutlook,
  batteryOutlookText,
  batteryToday,
  buildWeekEnergy,
  exportCreditText,
  gridNetText,
  gridToday,
  kwhNumber,
  selfPoweredShare,
  todayTimeline,
  type TimelineTone,
  type WeekEnergyDay,
} from '@/features/energy/overviewView'
import {
  useDailySummary,
  useEnergyProfile,
  useHomeTimeZone,
  useHourly,
  useLiveEnergy,
  useWeekGeneration,
} from '@/features/energy/queries'
import {
  BATTERY_STATE_LABEL,
  GRID_STATE_LABEL,
  batteryFlow,
  formatKw,
  formatKwh,
  gridFlow,
  hasBattery,
  hasGrid,
  systemKind,
  type SystemKind,
} from '@/features/energy/systemView'
import { coverageNote, savingsState } from '@/features/energy/weekSeries'
import { useRecommendationAction, useRecommendations } from '@/features/recommendations/queries'
import { cn } from '@/lib/cn'
import { greeting } from '@/lib/dates'
import { formatInr } from '@/lib/format'

/** The active home's system kind; `null` while the profile loads or if it failed. */
function useSystem() {
  const profile = useEnergyProfile()
  return { profile: profile.data, kind: systemKind(profile.data), status: profile.status }
}

const Line = ({ children, className }: { children: ReactNode; className?: string }) => (
  <span className={cn('block', className)}>{children}</span>
)

// ---------------------------------------------------------------------------------------------------------------
// Right now strip

function RightNow({ live, kind }: { live: LiveEnergy | undefined; kind: SystemKind | null }) {
  const battery = live && hasBattery(kind) ? batteryFlow(live) : null
  const grid = live && hasGrid(kind) ? gridFlow(live, kind) : null
  const items: { label: string; value: string; dot: string }[] = live
    ? [
        { label: 'Solar', value: formatKw(live.solar.power_kw), dot: 'bg-solar' },
        { label: 'Home', value: formatKw(live.load.power_kw), dot: 'bg-ink' },
        ...(battery
          ? [
              {
                label: 'Battery',
                value:
                  battery.state === 'idle'
                    ? 'Idle'
                    : `${BATTERY_STATE_LABEL[battery.state]} ${formatKw(battery.powerKw)}`,
                dot: 'bg-volta',
              },
            ]
          : []),
        ...(grid
          ? [
              {
                label: 'Grid',
                value:
                  grid.state === 'importing' || grid.state === 'exporting'
                    ? `${GRID_STATE_LABEL[grid.state]} ${formatKw(grid.powerKw)}`
                    : GRID_STATE_LABEL[grid.state],
                dot: 'bg-silver',
              },
            ]
          : []),
      ]
    : []
  return (
    <section
      aria-label="Right now"
      className="app-card flex flex-col gap-3 px-4 py-3 sm:flex-row sm:items-center sm:justify-between"
    >
      <div className="flex min-w-0 flex-wrap items-center gap-x-4 gap-y-1.5 text-[12px]">
        <span className="flex items-center gap-1.5 text-[10px] tracking-[0.08em] text-mute uppercase">
          <span className="relative flex size-1.5 text-success" aria-hidden>
            <span className="absolute inset-0 animate-ping rounded-full bg-current opacity-60" />
            <span className="relative size-1.5 rounded-full bg-current" />
          </span>
          Right now
        </span>
        {live ? (
          <ul className="flex flex-wrap items-center gap-x-4 gap-y-1.5">
            {items.map((item) => (
              <li key={item.label} className="flex items-center gap-1.5 whitespace-nowrap">
                <span aria-hidden className={cn('size-2 rounded-full', item.dot)} />
                <span className="text-mute">{item.label}</span>
                <span className="font-mono text-ink tabular">{item.value}</span>
              </li>
            ))}
          </ul>
        ) : (
          <Skeleton className="h-4 w-56" />
        )}
      </div>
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

function GridTile({
  daily,
  profile,
  live,
  kind,
  loading,
}: {
  daily: DailySummary | undefined
  profile: EnergyProfile | undefined
  live: LiveEnergy | undefined
  kind: SystemKind | null
  loading: boolean
}) {
  const grid = gridToday(daily, profile)
  const credit = exportCreditText(grid)
  const outage = live ? gridFlow(live, kind).state === 'outage' : false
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
        <dl className="mt-2 grid grid-cols-2 gap-3">
          <div>
            <dt className="text-[10px] text-mute">Imported</dt>
            <dd className="font-mono text-[17px] leading-none font-semibold text-ink tabular sm:text-[20px]">
              {kwhNumber(grid.importKwh)}
              <span className="ml-1 block text-[10px] font-normal text-mute sm:inline">kWh</span>
            </dd>
          </div>
          <div>
            <dt className="text-[10px] text-mute">Exported</dt>
            <dd className="font-mono text-[17px] leading-none font-semibold text-ink tabular sm:text-[20px]">
              {kwhNumber(grid.exportKwh)}
              <span className="ml-1 block text-[10px] font-normal text-mute sm:inline">kWh</span>
            </dd>
          </div>
        </dl>
      ) : (
        <p className="mt-2 font-mono text-[26px] leading-none font-semibold text-ink">—</p>
      )}
      <p className="mt-auto pt-3 text-[10px] text-mute">
        {grid ? (
          <>
            <Line>{gridNetText(grid)}</Line>
            {credit && <Line className="text-success">{credit}</Line>}
          </>
        ) : (
          !loading && <Line>No readings stored yet today</Line>
        )}
        {outage && <Line className="text-danger">Grid outage right now</Line>}
      </p>
    </div>
  )
}

function TodayTiles() {
  const { profile, kind, status: profileStatus } = useSystem()
  const { data: live, isPending: livePending } = useLiveEnergy()
  const { data: daily, status: dailyStatus } = useDailySummary()
  const homeZone = useHomeTimeZone()
  const timeZone = daily?.timezone || homeZone
  const dailyLoading = dailyStatus === 'pending'
  const withData = daily && daily.reading_count > 0 ? daily : undefined
  const noReadings = !dailyLoading && !withData
  const partial = withData?.is_partial ? (coverageNote(withData) ?? 'Partial day') : null
  const savings = savingsState(daily, dailyStatus)
  const share = selfPoweredShare(daily, kind)

  if (profileStatus === 'pending') {
    return (
      <div className="grid grid-cols-2 gap-[14px] xl:grid-cols-4">
        {[0, 1, 2, 3].map((i) => (
          <Skeleton key={i} className="h-[112px] w-full rounded-[18px]" />
        ))}
      </div>
    )
  }

  const empty = noReadings
    ? dailyStatus === 'error'
      ? 'Couldn’t load today’s data'
      : 'No readings stored yet today'
    : null

  const solar = (
    <StatTile
      key="solar"
      label="Solar today"
      icon={<SunIcon />}
      loading={dailyLoading}
      value={withData ? kwhNumber(withData.solar_generation_kwh) : '—'}
      unit={withData ? 'kWh' : undefined}
      footerTone="muted"
      footer={
        empty ?? (
          <>
            {partial && <Line>Partial · {partial}</Line>}
            {hasGrid(kind) && savings.kind === 'value' && (
              <Line className="text-success">Saved {savings.text} vs your grid tariff</Line>
            )}
            {hasGrid(kind) && savings.kind === 'unavailable' && savings.action === 'tariff' && (
              <Link to="/app/settings/tariff" className="block underline underline-offset-2 hover:text-ink">
                {savings.detail}
              </Link>
            )}
            {!partial && !hasGrid(kind) && <Line>Generated since midnight</Line>}
          </>
        )
      }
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
      footerTone="muted"
      footer={
        empty ?? (
          <>
            {kind === 'hybrid' && share !== null && <Line>{Math.round(share)}% not from the grid</Line>}
            {withData?.peak_load_kw != null && <Line>Peak demand {formatKw(withData.peak_load_kw)}</Line>}
          </>
        )
      }
    />
  )

  const flow = live ? batteryFlow(live) : null
  const outlookText = batteryOutlookText(batteryOutlook(live, profile, new Date(), timeZone))
  const battery = (
    <StatTile
      key="battery"
      label="Battery"
      icon={<BatteryIcon />}
      loading={livePending}
      value={live ? String(Math.round(live.battery.soc_percent)) : '—'}
      unit={live ? '%' : undefined}
      footerTone="muted"
      footer={
        live && flow ? (
          <>
            <Line
              className={
                flow.state === 'discharging'
                  ? 'text-accent-ink'
                  : flow.state === 'charging'
                    ? 'text-success'
                    : undefined
              }
            >
              {flow.state === 'idle'
                ? 'Idle'
                : `${BATTERY_STATE_LABEL[flow.state]} · ${formatKw(flow.powerKw)}`}
            </Line>
            {outlookText && <Line>{outlookText}</Line>}
          </>
        ) : (
          'Waiting for live data'
        )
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
      footerTone="muted"
      footer={empty ?? (batteryDay ? `Charged ${formatKwh(batteryDay.chargedKwh)} today` : undefined)}
    />
  )

  const selfPowered = (
    <StatTile
      key="self"
      label="Not from the grid"
      icon={<ShieldIcon />}
      loading={dailyLoading}
      value={share !== null ? String(Math.round(share)) : '—'}
      unit={share !== null ? '%' : undefined}
      footerTone="muted"
      footer={
        empty ??
        (withData && share !== null
          ? `${formatKwh(Math.max(0, withData.home_consumption_kwh - withData.grid_import_kwh))} of ${formatKwh(withData.home_consumption_kwh)} came from solar`
          : 'Not enough home use yet today')
      }
    />
  )

  const grid = (
    <GridTile key="grid" daily={daily} profile={profile} live={live} kind={kind} loading={dailyLoading} />
  )

  const tiles =
    kind === 'off_grid'
      ? [solar, home, battery, batteryUse]
      : kind === 'hybrid'
        ? [solar, home, battery, grid]
        : kind === 'on_grid'
          ? [solar, home, grid, selfPowered]
          : [solar, home]

  return (
    <div className="flex flex-col gap-2">
      <div className="stagger grid grid-cols-2 gap-[14px] xl:grid-cols-4">{tiles}</div>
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

function WeekCard({ kind }: { kind: SystemKind | null }) {
  const { days, today, isPending } = useWeekGeneration()
  const week = buildWeekEnergy(days, today)
  const allPending = isPending && week.days.every((d) => d.state === 'loading')
  const withData = week.days.filter((d) => d.kwh !== null)
  const totalSolar = withData.reduce((sum, d) => sum + (d.kwh ?? 0), 0)
  const totalHome = withData.reduce((sum, d) => sum + (d.homeKwh ?? 0), 0)
  const showGrid = hasGrid(kind)
  return (
    <Card title="Last 7 days" action={<Badge>Energy · kWh</Badge>} className="lg:col-span-2">
      {allPending ? (
        <Skeleton className="h-[160px] w-full" />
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
                  <LegendSwatch className="bg-success" label="Exported" />
                </ul>
              </div>
              <GroupedBars
                ariaLabel="Energy imported from and exported to the grid per day for the last 7 days"
                height={80}
                maxValue={week.maxGridKwh}
                series={[
                  { key: 'import', label: 'Imported', fillClass: 'fill-steel' },
                  { key: 'export', label: 'Exported', fillClass: 'fill-success' },
                ]}
                data={week.days.map((day) => ({
                  label: dayLabel(day),
                  values: [day.importKwh, day.exportKwh],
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
      {(week.hasPartial || week.hasNoData) && !allPending && (
        <ul className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-[10px] text-mute">
          {week.hasPartial && (
            <LegendSwatch className="border border-dashed border-volta bg-solar/40" label="Partial day" />
          )}
          {week.hasNoData && <LegendSwatch className="border border-dashed border-mute" label="No data" />}
        </ul>
      )}
      {week.helper && <p className="mt-2 text-[11px] text-ink-2">{week.helper}</p>}
      {withData.length > 0 && (
        <p className="mt-4 border-t border-line pt-3 text-[11px] text-mute">
          {withData.length === 1 ? '1 day' : `${withData.length} days`} with data:{' '}
          <span className="font-mono text-ink">{formatKwh(totalSolar)}</span> generated ·{' '}
          <span className="font-mono text-ink">{formatKwh(totalHome)}</span> used
          {week.hasPartial && ' (includes partial days)'}
        </p>
      )}
    </Card>
  )
}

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
                  <span className="font-mono text-[16px] font-semibold text-success">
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
              <Button
                size="xs"
                variant="subtle"
                disabled={act.isPending}
                onClick={() => act.mutate({ id: top.id, action: 'acted' })}
              >
                Accept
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
              <p role="alert" className="mt-2 text-[11px] text-danger">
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

function TimelineCard({ kind }: { kind: SystemKind | null }) {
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
          title={hasReadings ? 'Nothing notable yet today' : 'Waiting for today’s first readings'}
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
      {hourly && <p className="mt-4 text-[10px] text-mute">Times are hour blocks on your home’s clock.</p>}
    </Card>
  )
}

// ---------------------------------------------------------------------------------------------------------------

export default function OverviewPage() {
  const user = useAppSelector(selectUser)
  const { data: live } = useLiveEnergy()
  const { kind } = useSystem()
  const firstName = user?.name.split(' ')[0] ?? 'there'
  // A missing balance flag means "not checked", not a failure: only a reported imbalance or a battery fault needs attention.
  const healthy = live ? live.energy_balance_valid !== false && !live.battery.fault_code : null
  return (
    <>
      <PageHeader
        title={`${greeting()}, ${firstName}.`}
        subtitle="Here’s how your day is going — energy so far today and over the last week."
        actions={
          healthy !== null && (
            <Badge tone={healthy ? 'green' : 'orange'} dot>
              {healthy ? 'System healthy' : 'Needs attention'}
            </Badge>
          )
        }
      />
      <div className="flex flex-col gap-[14px]">
        <RightNow live={live} kind={kind} />
        <TodayTiles />
        <div className="stagger grid gap-[14px] lg:grid-cols-3">
          <WeekCard kind={kind} />
          <RecommendCard />
        </div>
        <TimelineCard kind={kind} />
      </div>
    </>
  )
}
