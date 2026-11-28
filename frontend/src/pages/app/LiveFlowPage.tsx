import { useState } from 'react'
import { Badge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { Segmented } from '@/components/app/Choice'
import { PageHeader } from '@/components/app/PageHeader'
import { EmptyState, Skeleton } from '@/components/app/States'
import { StatTile } from '@/components/app/StatTile'
import { AreaChart } from '@/components/charts/AreaChart'
import { FlowDiagram } from '@/components/charts/FlowDiagram'
import { BatteryIcon, GridIcon, HomeIcon, LockIcon, SunIcon } from '@/components/ui/icons'
import { batteryNet, gridNet } from '@/features/energy/derive'
import { useEnergyProfile, useHourly, useLiveEnergy } from '@/features/energy/queries'
import { formatNumber } from '@/lib/format'

type View = 'live' | 'replay'

export default function LiveFlowPage() {
  const [view, setView] = useState<View>('live')
  const { data: live, isPending } = useLiveEnergy()
  const { data: hourly } = useHourly()
  const { data: profile } = useEnergyProfile()
  const [hour, setHour] = useState<number | null>(null)

  const buckets = hourly?.buckets ?? []
  const replay = hour !== null ? buckets[hour] : undefined
  const net = live ? batteryNet(live) : 0
  const grid = live ? gridNet(live) : 0
  const solarIn = live ? live.solar.power_kw + live.grid.import_power_kw + live.battery.discharge_power_kw : 0
  const out = live ? live.load.power_kw + live.grid.export_power_kw + live.battery.charge_power_kw : 0

  return (
    <>
      <PageHeader
        title="Live energy flow"
        subtitle="Where every watt comes from and goes to, right now."
        actions={
          <Segmented
            label="View"
            value={view}
            onChange={setView}
            options={[
              { value: 'live', label: 'Live' },
              { value: 'replay', label: 'Today replay' },
            ]}
          />
        }
      />
      <div className="flex flex-col gap-[14px]">
        <div className="stagger grid grid-cols-2 gap-[14px] xl:grid-cols-4">
          <StatTile
            label="Solar"
            icon={<SunIcon />}
            loading={isPending}
            value={live ? formatNumber(live.solar.power_kw, 2) : '—'}
            unit="kW"
            footer={profile ? `${profile.panel_qty} panels · ${profile.solar_capacity_kwp} kWp` : undefined}
          />
          <StatTile
            label="Home"
            icon={<HomeIcon />}
            loading={isPending}
            value={live ? formatNumber(live.load.power_kw, 2) : '—'}
            unit="kW"
            footer="Live load"
            footerTone="muted"
          />
          <StatTile
            label="Battery"
            icon={<BatteryIcon />}
            loading={isPending}
            value={live ? `${net >= 0 ? '+' : ''}${formatNumber(net, 2)}` : '—'}
            unit="kW"
            footer={live ? `${Math.round(live.battery.soc_percent)}% charged` : undefined}
          />
          <StatTile
            label={grid < 0 ? 'Grid export' : 'Grid import'}
            icon={<GridIcon />}
            loading={isPending}
            value={live ? formatNumber(Math.abs(grid), 2) : '—'}
            unit="kW"
            footer={live?.grid.status}
            footerTone="muted"
          />
        </div>

        <Card
          title="Your energy network"
          action={
            <Badge tone={view === 'live' ? 'green' : 'yellow'} dot>
              {view === 'live' ? 'Live' : 'Replay'}
            </Badge>
          }
        >
          {view === 'live' ? (
            <div className="mx-auto max-w-[880px] py-4">
              <FlowDiagram live={live} />
            </div>
          ) : !buckets.length ? (
            <EmptyState
              title="No readings yet today"
              body="Replay appears once Volta has a few hours of data."
            />
          ) : (
            <div className="py-2">
              <div className="mb-3 flex items-baseline justify-between text-[12px]">
                <span className="text-mute">
                  {hour === null ? 'Drag across the day' : `${String(hour).padStart(2, '0')}:00`}
                </span>
                {replay && (
                  <span className="font-mono text-ink">
                    {formatNumber(replay.solar_generation_kwh, 2)} kWh solar ·{' '}
                    {formatNumber(replay.home_consumption_kwh, 2)} kWh home
                  </span>
                )}
              </div>
              <AreaChart
                ariaLabel="Solar generation by hour today"
                points={buckets.map((b, i) => ({ x: i, y: b.solar_generation_kwh }))}
                height={160}
              />
              <input
                type="range"
                aria-label="Replay hour"
                min={0}
                max={Math.max(0, buckets.length - 1)}
                value={hour ?? 0}
                onChange={(event) => setHour(Number(event.target.value))}
                className="mt-3 h-11 w-full accent-volta"
              />
            </div>
          )}
        </Card>

        <div className="grid gap-[14px] lg:grid-cols-2">
          <Card title="Power balance">
            {live ? (
              <div className="flex flex-col gap-3 text-[12px]">
                <div className="flex justify-between">
                  <span className="text-mute">Sources (sun + grid + battery)</span>
                  <span className="font-mono text-ink">{formatNumber(solarIn, 2)} kW</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-mute">Uses (home + export + charging)</span>
                  <span className="font-mono text-ink">{formatNumber(out, 2)} kW</span>
                </div>
                <Badge tone={live.energy_balance_valid ? 'green' : 'orange'} dot className="w-fit">
                  {live.energy_balance_valid
                    ? 'Balanced'
                    : `Off by ${formatNumber(live.energy_balance_error_kw, 2)} kW`}
                </Badge>
              </div>
            ) : (
              <Skeleton className="h-20 w-full" />
            )}
          </Card>
          <Card title="Appliances right now">
            {!live?.devices.length ? (
              <EmptyState title="No smart plugs reporting" />
            ) : (
              <ul className="divide-y divide-line">
                {live.devices.map((device) => (
                  <li
                    key={device.device_id}
                    className="flex items-center justify-between gap-3 py-2.5 text-[12px]"
                  >
                    <span className="flex items-center gap-2 text-ink">
                      {device.critical && <LockIcon size={13} className="text-volta" />}
                      {device.device_name}
                    </span>
                    <span className="font-mono text-ink-2">
                      {device.current_state === 'on'
                        ? `${formatNumber(device.current_power_kw, 2)} kW`
                        : 'off'}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>
    </>
  )
}
