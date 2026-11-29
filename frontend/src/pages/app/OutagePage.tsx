import { Link } from 'react-router'
import { Badge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { PageHeader } from '@/components/app/PageHeader'
import { AreaChart } from '@/components/charts/AreaChart'
import { LockIcon } from '@/components/ui/icons'
import { isGridDown } from '@/features/energy/derive'
import { useEnergyProfile, useLiveEnergy } from '@/features/energy/queries'
import { backupHoursAboveReserve, formatDuration } from '@/features/energy/systemView'
import { useOnboardingSummary } from '@/features/onboarding/queries'
import { formatNumber } from '@/lib/format'

export default function OutagePage() {
  const { data: live } = useLiveEnergy()
  const { data: profile } = useEnergyProfile()
  const { data: summary } = useOnboardingSummary()
  // The energy profile is what backup is computed from; onboarding is only a fallback for the label.
  const reserve = profile?.battery_minimum_soc_percent ?? summary?.battery?.reserve_pct ?? 20
  const real = isGridDown(live)
  const hours = backupHoursAboveReserve(live, profile)
  const soc = live?.battery.soc_percent ?? 0
  const devices = live?.devices ?? []
  const essential = devices.filter((d) => d.critical)
  const paused = devices.filter((d) => !d.critical)
  const drain = hours && hours > 0 ? (soc - reserve) / hours : 0
  const curve = Array.from({ length: 13 }, (_, i) => ({
    x: i,
    y: Math.max(reserve, soc - drain * (i * ((hours ?? 0) / 12))),
  }))

  return (
    <div className="-mx-4 -mt-6 min-h-full bg-[radial-gradient(circle_at_50%_0%,rgba(255,106,19,0.18),transparent_55%)] px-4 pt-6 sm:-mx-6 sm:px-6 lg:-mx-8 lg:-mt-[29px] lg:px-8 lg:pt-[29px]">
      <PageHeader
        eyebrow={real ? 'Grid offline' : 'Outage rehearsal'}
        title={real ? 'Running on your battery.' : 'If the grid drops now…'}
        subtitle={
          real
            ? 'Essential loads come first. Volta will tell you when the grid is back.'
            : 'A rehearsal using your live battery level. Nothing in your home is switched.'
        }
        actions={
          <>
            <Badge tone={real ? 'red' : 'yellow'} dot>
              {real ? 'GRID OFFLINE' : 'SIMULATION'}
            </Badge>
            <Link
              to="/app/alerts"
              className="inline-flex h-9 items-center rounded-[9px] border border-line px-3 text-[12px] text-ink"
            >
              {real ? 'Back to alerts' : 'End rehearsal'}
            </Link>
          </>
        }
      />
      <div className="flex flex-col gap-[14px]">
        <Card className="items-center border-volta/40 text-center">
          <p className="text-[11px] tracking-[0.12em] text-mute uppercase">Backup remaining</p>
          <p className="mt-2 font-mono text-[56px] leading-none font-semibold text-sunrise tabular sm:text-[72px]">
            {formatDuration(hours)}
          </p>
          <p className="mt-3 text-[12px] text-ink-2">
            At {live ? formatNumber(live.load.power_kw, 2) : '—'} kW, stopping at your {reserve}% reserve
          </p>
        </Card>
        <div className="grid gap-[14px] lg:grid-cols-3">
          <Card title="Battery">
            <p className="font-mono text-[32px] text-ink">{Math.round(soc)}%</p>
            <div className="relative mt-3 h-3 rounded-full bg-surface-2">
              <div className="h-full rounded-full bg-sunrise" style={{ width: `${soc}%` }} />
              <span
                className="absolute -top-1 h-5 w-px bg-silver"
                style={{ left: `${reserve}%` }}
                aria-label={`${reserve}% reserve`}
              />
            </div>
            <p className="mt-2 text-[11px] text-mute">Reserve {reserve}% is never crossed</p>
          </Card>
          <Card title="Essential loads · running">
            <ul className="flex flex-col gap-2 text-[12px]">
              {(essential.length ? essential : [{ device_id: 'fridge', device_name: 'Fridge' }]).map((d) => (
                <li key={d.device_id} className="flex items-center justify-between">
                  <span className="flex items-center gap-2 text-ink">
                    <LockIcon size={13} className="text-volta" /> {d.device_name}
                  </span>
                  <Badge tone="green">ON</Badge>
                </li>
              ))}
            </ul>
          </Card>
          <Card title="Non-essential · paused">
            <ul className="flex flex-col gap-2 text-[12px]">
              {paused.length ? (
                paused.map((d) => (
                  <li key={d.device_id} className="flex items-center justify-between">
                    <span className="text-ink-2">{d.device_name}</span>
                    <Badge>PAUSED</Badge>
                  </li>
                ))
              ) : (
                <li className="text-mute">No flexible loads reporting</li>
              )}
            </ul>
          </Card>
        </div>
        <Card title="Battery projection to reserve">
          <AreaChart
            ariaLabel="Projected battery level until reserve"
            points={curve}
            color="#FF6A13"
            yMax={100}
            threshold={{ value: reserve, label: `${reserve}% reserve` }}
            height={160}
          />
        </Card>
      </div>
    </div>
  )
}
