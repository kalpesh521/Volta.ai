import { Link } from 'react-router'
import { Badge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { PageHeader } from '@/components/app/PageHeader'
import { Skeleton } from '@/components/app/States'
import { AreaChart } from '@/components/charts/AreaChart'
import { LockIcon } from '@/components/ui/icons'
import { isGridDown } from '@/features/alerts/grid'
import { formatBackup, outagePlan, projection, type OutagePlan } from '@/features/alerts/outage'
import { useEnergyProfile, useHomeTimeZone, useLiveEnergy } from '@/features/energy/queries'
import { NOT_REPORTED } from '@/features/energy/reported'
import { formatNumber } from '@/lib/format'

const BACK_LINK =
  'inline-flex h-9 items-center rounded-[9px] border border-line px-3 text-[12px] text-ink hover:border-line-strong'

export default function OutagePage() {
  const { data: live } = useLiveEnergy()
  const { data: profile, isPending } = useEnergyProfile()
  const timeZone = useHomeTimeZone()
  const real = isGridDown(live)
  const plan = outagePlan(live, profile)

  return (
    <div className="-mx-4 -mt-6 min-h-full bg-[radial-gradient(circle_at_50%_0%,rgba(255,106,19,0.18),transparent_55%)] px-4 pt-6 sm:-mx-6 sm:px-6 lg:-mx-8 lg:-mt-[29px] lg:px-8 lg:pt-[29px]">
      <PageHeader
        eyebrow={real ? 'Grid offline' : 'Power cut planner'}
        title={real ? 'The grid is down.' : 'If the power goes out now…'}
        subtitle={
          real
            ? 'Volta will tell you when the grid is back.'
            : 'An estimate from your live battery level. Nothing in your home is switched.'
        }
        actions={
          <>
            <Badge tone={real ? 'red' : 'yellow'} dot>
              {real ? 'GRID OFFLINE' : 'ESTIMATE'}
            </Badge>
            <Link to="/app/alerts" className={BACK_LINK}>
              Back to alerts
            </Link>
          </>
        }
      />
      {isPending || plan === null ? (
        <Skeleton className="h-48 w-full" />
      ) : plan.kind === 'no_battery' ? (
        <NoBackup />
      ) : plan.kind === 'level_unknown' ? (
        <LevelUnknown reservePercent={plan.reservePercent} />
      ) : (
        <BatteryBackup plan={plan} timeZone={timeZone} measuredKw={live?.load.power_kw ?? null} />
      )}
    </div>
  )
}

function LevelUnknown({ reservePercent }: { reservePercent: number }) {
  return (
    <Card className="items-center border-volta/40 text-center">
      <p className="text-[11px] tracking-[0.12em] text-mute uppercase">Backup during a power cut</p>
      <p className="mt-2 font-mono text-[48px] leading-none font-semibold text-ink tabular" title={NOT_REPORTED}>
        —
      </p>
      <p className="mx-auto mt-4 max-w-[520px] text-[13px] text-ink-2">
        Your inverter does not report the battery level, so Volta can’t estimate how long it would last.
      </p>
      <p className="mx-auto mt-2 max-w-[520px] text-[12px] text-mute">
        Your battery keeps a {Math.round(reservePercent)}% reserve for backup. Check the level in your inverter’s
        own app.
      </p>
    </Card>
  )
}

function NoBackup() {
  return (
    <Card className="items-center border-volta/40 text-center">
      <p className="text-[11px] tracking-[0.12em] text-mute uppercase">Backup during a power cut</p>
      <p className="mt-2 font-mono text-[48px] leading-none font-semibold text-ink tabular">None</p>
      <p className="mx-auto mt-4 max-w-[520px] text-[13px] text-ink-2">
        Your on-grid inverter switches off during a power cut for line-worker safety (anti-islanding). Add a battery
        or hybrid inverter for backup.
      </p>
      <p className="mx-auto mt-2 max-w-[520px] text-[12px] text-mute">
        Your panels start working again on their own as soon as the grid returns.
      </p>
    </Card>
  )
}

function BatteryBackup({
  plan,
  timeZone,
  measuredKw,
}: {
  plan: Extract<OutagePlan, { kind: 'battery' }>
  timeZone: string
  measuredKw: number | null
}) {
  const curve = plan.hours >= 0.1 ? projection(plan, new Date(), timeZone) : null
  const reserve = Math.round(plan.reservePercent)
  return (
    <div className="flex flex-col gap-[14px]">
      <Card className="items-center border-volta/40 text-center">
        <p className="text-[11px] tracking-[0.12em] text-mute uppercase">Backup for essential loads</p>
        <p className="mt-2 font-mono text-[56px] leading-none font-semibold text-sunrise tabular sm:text-[72px]">
          {formatBackup(plan.hours)}
        </p>
        <p className="mt-3 text-[12px] text-ink-2">
          {formatNumber(plan.usableKwh, 1)} kWh above your {reserve}% reserve, running{' '}
          {formatNumber(plan.loadKw, 2)} kW
          {plan.loadSource === 'critical_devices' ? ' of essential appliances' : ' (your present load)'}
        </p>
        {plan.loadSource === 'measured' && (
          <p className="mt-1 text-[11px] text-mute">
            No appliance is marked essential in your profile, so this uses what the home draws now
            {measuredKw !== null ? ` (${formatNumber(measuredKw, 2)} kW)` : ''}. Mark essentials in your home setup
            for a better estimate.
          </p>
        )}
        {plan.daytimePv && (
          <p className="mt-1 text-[11px] text-mute">
            In daylight your hybrid inverter keeps using solar during a cut, so backup lasts longer than this.
          </p>
        )}
        {plan.overRating && plan.ratingKw !== null && (
          <p className="mt-2 text-[12px] text-danger-ink">
            Your essential loads ({formatNumber(plan.loadKw, 1)} kW) are more than the inverter's{' '}
            {formatNumber(plan.ratingKw, 1)} kW backup rating. It may trip during a cut, so mark fewer essentials.
          </p>
        )}
      </Card>
      <div className="grid gap-[14px] lg:grid-cols-3">
        <Card title="Battery">
          <p className="font-mono text-[32px] text-ink">{Math.round(plan.socPercent)}%</p>
          <div className="relative mt-3 h-3 rounded-full bg-surface-2">
            <div className="h-full rounded-full bg-sunrise" style={{ width: `${plan.socPercent}%` }} />
            <span
              className="absolute -top-1 h-5 w-px bg-silver"
              style={{ left: `${plan.reservePercent}%` }}
              aria-label={`${reserve}% reserve`}
            />
          </div>
          <p className="mt-2 text-[11px] text-mute">The inverter stops at your {reserve}% reserve</p>
        </Card>
        <Card title="Essential loads">
          {plan.essentials.length ? (
            <ul className="flex flex-col gap-2 text-[12px]">
              {plan.essentials.map((d) => (
                <li key={d.device_id} className="flex items-center justify-between">
                  <span className="flex items-center gap-2 text-ink">
                    <LockIcon size={13} className="text-volta-ink" /> {d.device_name}
                  </span>
                  <span className="font-mono text-mute">{formatNumber(d.rated_power_kw, 2)} kW</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-[12px] text-mute">None marked yet.</p>
          )}
        </Card>
        <Card title="Switch these off manually">
          {plan.others.length ? (
            <ul className="flex flex-col gap-2 text-[12px]">
              {plan.others.map((d) => (
                <li key={d.device_id} className="flex items-center justify-between">
                  <span className="text-ink-2">{d.device_name}</span>
                  <span className="font-mono text-mute">{formatNumber(d.rated_power_kw, 2)} kW</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-[12px] text-mute">No other appliances in your profile.</p>
          )}
          <p className="mt-3 text-[11px] text-mute">Volta does not switch anything off for you during a cut.</p>
        </Card>
      </div>
      {curve && (
        <Card title="Battery level until the reserve">
          <AreaChart
            ariaLabel="Projected battery level until reserve"
            points={curve.points}
            xLabels={curve.labels}
            color="#FF6A13"
            yMax={100}
            threshold={{ value: plan.reservePercent, label: `${reserve}% reserve` }}
            height={160}
          />
        </Card>
      )}
    </div>
  )
}
