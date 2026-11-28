import { Link, useNavigate } from 'react-router'
import { useAppSelector } from '@/app/hooks'
import { Badge } from '@/components/app/Badge'
import { SuryaaOrb } from '@/components/app/Brand'
import { Card } from '@/components/app/Card'
import { PageHeader } from '@/components/app/PageHeader'
import { EmptyState, ErrorState, Skeleton } from '@/components/app/States'
import { StatTile } from '@/components/app/StatTile'
import { AnimatedNumber } from '@/components/motion/AnimatedNumber'
import { Bars } from '@/components/charts/Bars'
import { FlowDiagram } from '@/components/charts/FlowDiagram'
import { Button } from '@/components/ui/Button'
import { BatteryIcon, BellIcon, HomeIcon, RupeeIcon, SunIcon, ShieldIcon } from '@/components/ui/icons'
import { useNotifications } from '@/features/alerts/queries'
import { selectUser } from '@/features/auth/authSlice'
import { batteryNet, selfPowered } from '@/features/energy/derive'
import { useDailySummary, useLiveEnergy, useWeekGeneration } from '@/features/energy/queries'
import { useRecommendationAction, useRecommendations } from '@/features/recommendations/queries'
import { errorMessage } from '@/api/errors'
import { formatTime, greeting, weekdayInitial } from '@/lib/dates'
import { formatInr, formatNumber } from '@/lib/format'

function StatRow() {
  const { data: live, isPending } = useLiveEnergy()
  const { data: today } = useDailySummary()
  const net = live ? batteryNet(live) : 0
  return (
    <div className="stagger grid grid-cols-2 gap-[14px] xl:grid-cols-4">
      <StatTile
        label="Solar generation"
        icon={<SunIcon />}
        loading={isPending}
        value={live ? <AnimatedNumber value={live.solar.power_kw} digits={2} /> : '—'}
        unit="kW"
        footer={today ? `${formatNumber(today.solar_generation_kwh)} kWh today` : undefined}
      />
      <StatTile
        label="Home consumption"
        icon={<HomeIcon />}
        loading={isPending}
        value={live ? <AnimatedNumber value={live.load.power_kw} digits={2} /> : '—'}
        unit="kW"
        footer={today ? `${formatNumber(today.home_consumption_kwh)} kWh today` : undefined}
      />
      <StatTile
        label="Battery level"
        icon={<BatteryIcon />}
        loading={isPending}
        value={live ? <AnimatedNumber value={Math.round(live.battery.soc_percent)} /> : '—'}
        unit="%"
        footerTone={net < 0 ? 'orange' : 'green'}
        footer={
          live
            ? net > 0.02
              ? `Charging · +${formatNumber(net)} kW`
              : net < -0.02
                ? `Discharging · ${formatNumber(-net)} kW`
                : 'Idle'
            : undefined
        }
      />
      <StatTile
        label="Savings today"
        icon={<RupeeIcon />}
        loading={!today}
        value={
          today?.estimated_savings != null ? (
            <AnimatedNumber value={today.estimated_savings} format={formatInr} />
          ) : (
            '—'
          )
        }
        footer="Based on your tariff"
      />
    </div>
  )
}

function GenerationCard() {
  const { days, isPending } = useWeekGeneration()
  const today = days.at(-1)?.summary
  const share = selfPowered(today)
  return (
    <Card title="Generation · last 7 days" action={<Badge>7 days</Badge>}>
      {isPending ? (
        <Skeleton className="h-[160px] w-full" />
      ) : (
        <Bars
          ariaLabel="Solar generation for the last 7 days"
          data={days.map((day) => ({
            label: weekdayInitial(day.date),
            value: day.summary?.solar_generation_kwh ?? 0,
          }))}
        />
      )}
      <dl className="mt-4 grid gap-2 border-t border-line pt-4 text-[12px]">
        <div className="flex items-center justify-between">
          <dt className="text-mute">Today so far</dt>
          <dd className="font-mono text-[16px] text-ink">
            {today ? `${formatNumber(today.solar_generation_kwh)} kWh` : '—'}
          </dd>
        </div>
        <div className="flex items-center justify-between">
          <dt className="text-mute">Self-powered</dt>
          <dd className="font-mono text-[16px] text-accent-ink">
            {share === null ? '—' : `${Math.round(share)}%`}
          </dd>
        </div>
      </dl>
    </Card>
  )
}

function InsightCard() {
  const navigate = useNavigate()
  const { data: recommendations } = useRecommendations()
  const { data: today } = useDailySummary()
  const { data: live } = useLiveEnergy()
  const top = recommendations?.[0]
  const headline =
    top?.title ??
    (live && live.solar.power_kw > live.load.power_kw
      ? 'Your solar generation is strong today.'
      : 'Your system is running normally.')
  const body =
    top?.narration ??
    top?.body ??
    (live
      ? `The battery is at ${Math.round(live.battery.soc_percent)}% and your home is using ${formatNumber(live.load.power_kw, 2)} kW right now.`
      : 'Suryaa is reading your live data.')
  return (
    <Card
      title="Suryaa’s insight"
      action={
        <Badge tone="green" dot>
          Ready
        </Badge>
      }
    >
      <div className="flex items-center gap-4">
        <SuryaaOrb size={56} />
        <p className="text-[11px] text-mute">A useful observation from your system</p>
      </div>
      <p className="mt-5 text-[15px] font-semibold text-ink">{headline}</p>
      <p className="mt-2 text-[12px] leading-relaxed text-ink-2">{body}</p>
      <div className="mt-5 flex items-center justify-between border-t border-line pt-4 text-[12px]">
        <span className="text-mute">Estimated savings today</span>
        <span className="font-mono text-[18px] text-accent-ink">
          {today?.estimated_savings != null ? formatInr(today.estimated_savings) : '—'}
        </span>
      </div>
      <Button
        className="mt-4 h-10 w-full rounded-[9px]"
        size="sm"
        onClick={() => navigate('/app/suryaa')}
        icon={<span aria-hidden>→</span>}
      >
        Ask Suryaa
      </Button>
    </Card>
  )
}

function RecommendedCard() {
  const { data, isPending, isError, error, refetch } = useRecommendations()
  const act = useRecommendationAction()
  return (
    <Card
      title="Recommended for today"
      action={
        <Link to="/app/recommendations" className="text-[11px] text-ink-2 hover:text-ink">
          View all →
        </Link>
      }
    >
      {isPending ? (
        <Skeleton className="h-24 w-full" />
      ) : isError ? (
        <ErrorState message={errorMessage(error)} onRetry={() => void refetch()} />
      ) : !data.length ? (
        <EmptyState
          icon={<ShieldIcon />}
          title="All caught up"
          body="No recommendations right now. Suryaa will suggest something when it can save you money."
        />
      ) : (
        <ul className="divide-y divide-line">
          {data.slice(0, 2).map((item) => (
            <li key={item.id} className="flex flex-col gap-3 py-3 first:pt-0 sm:flex-row sm:items-center">
              <span className="grid size-[34px] shrink-0 place-items-center rounded-[10px] border border-line text-accent-ink">
                <SunIcon size={16} />
              </span>
              <div className="min-w-0 flex-1">
                <p className="text-[13px] font-semibold text-ink">{item.title}</p>
                <p className="text-[11px] text-mute">{item.body}</p>
              </div>
              {item.impact.savings_inr != null && (
                <span className="font-mono text-[16px] font-semibold text-success">
                  Save ~{formatInr(item.impact.savings_inr)}
                </span>
              )}
              <Button
                size="xs"
                variant="subtle"
                disabled={act.isPending}
                onClick={() => act.mutate({ id: item.id, action: 'acted' })}
              >
                Accept
              </Button>
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}

function ActivityCard() {
  const { data, isPending } = useNotifications()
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
      ) : !data?.length ? (
        <EmptyState
          icon={<BellIcon />}
          title="No activity yet"
          body="Battery milestones, exports and alerts will show up here."
        />
      ) : (
        <ul className="flex flex-col gap-4">
          {data.slice(0, 3).map((item) => (
            <li key={item.id} className="flex items-start gap-3">
              <span className="rounded-full border border-solar/35 px-2.5 py-1 font-mono text-[10px] text-accent-ink">
                {formatTime(item.created_at)}
              </span>
              <div className="min-w-0">
                <p className="text-[13px] font-semibold text-ink">{item.title}</p>
                <p className="truncate text-[11px] text-mute">{item.body}</p>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}

export default function OverviewPage() {
  const user = useAppSelector(selectUser)
  const { data: live } = useLiveEnergy()
  const firstName = user?.name.split(' ')[0] ?? 'there'
  const healthy = live ? live.energy_balance_valid && !live.battery.fault_code : null
  return (
    <>
      <PageHeader
        title={`${greeting()}, ${firstName}.`}
        subtitle="Your home is powered by sunshine. Here’s what is happening right now."
        actions={
          healthy !== null && (
            <Badge tone={healthy ? 'green' : 'orange'} dot>
              {healthy ? 'System healthy' : 'Needs attention'}
            </Badge>
          )
        }
      />
      <div className="flex flex-col gap-[14px]">
        <StatRow />
        <div className="stagger grid gap-[14px] lg:grid-cols-2 xl:grid-cols-[1.25fr_0.9fr_0.95fr]">
          <Card
            title="Live energy flow"
            action={
              <Badge tone="green" dot>
                Live
              </Badge>
            }
            className="lg:col-span-2 xl:col-span-1"
          >
            <div className="flex h-full flex-col justify-center">
              <FlowDiagram live={live} />
              <ul className="mt-4 flex flex-wrap gap-4 text-[11px] text-ink-2">
                {[
                  ['Solar', 'bg-solar'],
                  ['Battery', 'bg-volta'],
                  ['Grid', 'bg-silver'],
                  ['Home', 'bg-ink'],
                ].map(([label, color]) => (
                  <li key={label} className="flex items-center gap-1.5">
                    <span className={`size-2 rounded-full ${color}`} />
                    {label}
                  </li>
                ))}
              </ul>
            </div>
          </Card>
          <GenerationCard />
          <InsightCard />
        </div>
        <div className="stagger grid gap-[14px] lg:grid-cols-2">
          <RecommendedCard />
          <ActivityCard />
        </div>
      </div>
    </>
  )
}
