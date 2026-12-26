import { Link } from 'react-router'
import type { Forecast } from '@/api/endpoints/insights'
import { errorMessage } from '@/api/errors'
import { Badge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { PageHeader } from '@/components/app/PageHeader'
import { EmptyState, ErrorState, Skeleton } from '@/components/app/States'
import { StatTile } from '@/components/app/StatTile'
import { AreaChart } from '@/components/charts/AreaChart'
import { SunIcon } from '@/components/ui/icons'
import { useEnergyProfile } from '@/features/energy/queries'
import { hasBattery, systemKind } from '@/features/energy/systemView'
import { useForecast } from '@/features/insights/forecastQueries'
import { axisLabels, batteryHeadline, savingLabel } from '@/features/insights/forecastView'
import { formatNumber } from '@/lib/format'

type SectionProps = { data: Forecast }

function ForecastCard({ data }: SectionProps) {
  if (data.forecast_status !== 'ok' || !data.points.length) {
    return (
      <Card title="Solar forecast · next 24 h">
        <EmptyState icon={<SunIcon />} title="No forecast yet" body={data.forecast_note ?? 'Check back in a few minutes.'} />
      </Card>
    )
  }
  return (
    <Card title={`Solar forecast · next ${data.hours} h`} action={<span className="text-[10px] text-mute">Low · likely · high</span>}>
      <AreaChart
        ariaLabel={`Solar forecast for the next ${data.hours} hours with its likely range`}
        points={data.points.map((p, i) => ({ x: i, y: p.likely, low: p.low, high: p.high }))}
        band
        dashed
        height={170}
        xLabels={axisLabels(data.points.map((p) => p.hour))}
      />
    </Card>
  )
}

function BatteryCard({ data }: SectionProps) {
  const plan = data.battery_plan
  return (
    <Card title="Battery plan · next 24 h" action={plan && <span className="text-[10px] text-mute">{batteryHeadline(plan)}</span>}>
      {plan ? (
        <AreaChart
          ariaLabel="Planned battery level through the next 24 hours"
          points={plan.points.map((p, i) => ({ x: i, y: p.soc }))}
          color="#FF6A13"
          yMax={100}
          threshold={{ value: plan.reserve_percent, label: `${Math.round(plan.reserve_percent)}% reserve` }}
          height={170}
          xLabels={axisLabels(plan.points.map((p) => p.hour))}
        />
      ) : (
        <EmptyState title="No battery plan right now" body={data.plan_note ?? 'Suryaa could not plan your battery for the next day.'} />
      )}
    </Card>
  )
}

function BestTimesCard({ data }: SectionProps) {
  const items = data.best_times
  return (
    <Card title="Best time to run">
      {items.length ? (
        <ul className="flex flex-col gap-2.5">
          {items.map((item) => (
            <li key={item.appliance} className="rounded-[12px] bg-field/60 px-3 py-2.5" title={item.basis}>
              <div className="flex items-center gap-3">
                <div className="min-w-0 flex-1">
                  <p className="text-[12px] font-semibold text-ink">{item.appliance}</p>
                  <p className="font-mono text-[11px] text-mute">
                    {item.window} · usually {item.usual_start}
                  </p>
                </div>
                <span className="font-mono text-[13px] text-success-ink">{savingLabel(item)}</span>
              </div>
              {item.unverified && (item.saving_inr ?? 0) >= 0.5 && (
                <Badge className="mt-2" tone="neutral">
                  Estimate · illustrative tariff
                </Badge>
              )}
            </li>
          ))}
        </ul>
      ) : (
        <EmptyState
          title="Nothing to schedule"
          body={data.plan_note ?? 'None of your controllable appliances needs moving.'}
          action={
            <Link to="/app/recommendations" className="text-[12px] text-accent-ink underline">
              See recommendations
            </Link>
          }
        />
      )}
    </Card>
  )
}

export default function InsightsPage() {
  const { data, isPending, isError, error, refetch } = useForecast(24)
  const { data: profile } = useEnergyProfile()
  const showBattery = hasBattery(systemKind(profile))

  return (
    <>
      <PageHeader title="Insights & forecast" subtitle="The next 24 hours of sun, your battery plan and the cheapest times to run things." />
      {isPending ? (
        <div className="flex flex-col gap-[14px]">
          <Skeleton className="h-24 w-full rounded-[16px]" />
          <Skeleton className="h-48 w-full rounded-[16px]" />
        </div>
      ) : isError ? (
        <Card>
          <ErrorState message={errorMessage(error)} onRetry={() => void refetch()} />
        </Card>
      ) : (
        <div className="flex flex-col gap-[14px]">
          <div className="grid gap-[14px] sm:grid-cols-3">
            <StatTile
              label="Expected generation"
              icon={<SunIcon />}
              value={data.expected_kwh != null ? formatNumber(data.expected_kwh) : '—'}
              unit="kWh"
              footer={
                data.expected_kwh_low != null && data.expected_kwh_high != null
                  ? `Next ${data.hours} h · likely (range ${formatNumber(data.expected_kwh_low)} to ${formatNumber(data.expected_kwh_high)})`
                  : `Next ${data.hours} h`
              }
              footerTone="muted"
            />
          </div>
          <div className={showBattery ? 'grid gap-[14px] lg:grid-cols-2' : 'grid gap-[14px]'}>
            <ForecastCard data={data} />
            {showBattery && <BatteryCard data={data} />}
          </div>
          <div className="grid gap-[14px] lg:grid-cols-2">
            <BestTimesCard data={data} />
          </div>
        </div>
      )}
    </>
  )
}
