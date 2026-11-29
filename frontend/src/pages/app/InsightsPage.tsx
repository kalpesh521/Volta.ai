import { SampleBadge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { ProgressBar } from '@/components/app/Choice'
import { PageHeader } from '@/components/app/PageHeader'
import { StatTile } from '@/components/app/StatTile'
import { AreaChart } from '@/components/charts/AreaChart'
import { PairedBars } from '@/components/charts/Bars'
import { CarIcon, SunIcon, WasherIcon, WaterIcon } from '@/components/ui/icons'
import { selfPowered } from '@/features/energy/derive'
import { useDailySummary, useEnergyProfile } from '@/features/energy/queries'
import { systemKind } from '@/features/energy/systemView'
import { formatInr } from '@/lib/format'
import { SAMPLE } from '@/mocks'

const ICONS = { water: WaterIcon, washer: WasherIcon, car: CarIcon } as const

export default function InsightsPage() {
  const { data: today } = useDailySummary()
  const { data: profile } = useEnergyProfile()
  const share = selfPowered(today, systemKind(profile))
  const { forecast, batteryPlan, bestTimes, monthly, importExport14, bankedCredits } = SAMPLE

  return (
    <>
      <PageHeader
        title="Insights & forecast"
        subtitle="Tomorrow’s sun, your battery plan and the cheapest times to run things."
        actions={<SampleBadge />}
      />
      <div className="flex flex-col gap-[14px]">
        <div className="grid gap-[14px] sm:grid-cols-3">
          <StatTile
            label="Expected generation"
            icon={<SunIcon />}
            value={forecast.expectedKwh}
            unit="kWh"
            footer="Tomorrow · likely"
          />
          <StatTile
            label="Self-sufficiency"
            value={share === null ? '—' : Math.round(share)}
            unit="%"
            footer="Today, from your meter"
          />
          <StatTile
            label="Banked credits"
            value={bankedCredits.units}
            unit="units"
            footer={`Worth ~${formatInr(bankedCredits.worthInr)}`}
            footerTone="orange"
          />
        </div>
        <div className="grid gap-[14px] lg:grid-cols-2">
          <Card
            title="Solar forecast · next 24 h"
            action={<span className="text-[10px] text-mute">Low · likely · high</span>}
          >
            <AreaChart
              ariaLabel="Solar forecast for the next 24 hours with confidence band"
              points={forecast.points.map((p) => ({ x: p.hour, y: p.likely, low: p.low, high: p.high }))}
              band
              dashed
              height={170}
              xLabels={['00', '06', '12', '18', '24']}
            />
          </Card>
          <Card
            title="Battery plan for tomorrow"
            action={<span className="text-[10px] text-mute">Full ~12:40 · reserve 20%</span>}
          >
            <AreaChart
              ariaLabel="Predicted battery level through the day"
              points={batteryPlan.map((p) => ({ x: p.hour, y: p.soc }))}
              color="#FF6A13"
              yMax={100}
              threshold={{ value: 20, label: '20% reserve' }}
              height={170}
              xLabels={['00', '06', '12', '18', '24']}
            />
          </Card>
        </div>
        <div className="grid gap-[14px] lg:grid-cols-3">
          <Card title="Best time to run">
            <ul className="flex flex-col gap-2.5">
              {bestTimes.map((item) => {
                const Icon = ICONS[item.icon]
                return (
                  <li
                    key={item.appliance}
                    className="flex items-center gap-3 rounded-[12px] bg-field/60 px-3 py-2.5"
                  >
                    <span className="text-accent-ink">
                      <Icon size={18} />
                    </span>
                    <div className="min-w-0 flex-1">
                      <p className="text-[12px] font-semibold text-ink">{item.appliance}</p>
                      <p className="font-mono text-[11px] text-mute">{item.window}</p>
                    </div>
                    <span className="font-mono text-[13px] text-success">~{formatInr(item.saving)}</span>
                  </li>
                )
              })}
            </ul>
          </Card>
          <Card title="Monthly comparison">
            <table className="w-full text-[12px]">
              <thead>
                <tr className="text-left text-[10px] text-mute uppercase">
                  <th className="pb-2 font-normal">kWh</th>
                  <th className="pb-2 text-right font-normal">This</th>
                  <th className="pb-2 text-right font-normal">Last</th>
                  <th className="pb-2 text-right font-normal">Last yr</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {monthly.map((row) => (
                  <tr key={row.label}>
                    <td className="py-2 text-ink-2">{row.label}</td>
                    <td className="py-2 text-right font-mono text-ink">{row.thisMonth}</td>
                    <td className="py-2 text-right font-mono text-mute">{row.lastMonth}</td>
                    <td className="py-2 text-right font-mono text-mute">{row.lastYear}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
          <Card title="Import vs export · 14 days">
            <PairedBars
              ariaLabel="Grid import and export for the last 14 days"
              data={importExport14.map((d) => ({ label: `Day ${d.day}`, a: d.import, b: d.export }))}
            />
            <div className="mt-3 flex gap-4 text-[11px] text-ink-2">
              <span className="flex items-center gap-1.5">
                <span className="size-2 rounded-full bg-silver" /> Import
              </span>
              <span className="flex items-center gap-1.5">
                <span className="size-2 rounded-full bg-solar" /> Export
              </span>
            </div>
            <div className="mt-4 border-t border-line pt-4">
              <div className="mb-2 flex justify-between text-[11px]">
                <span className="text-mute">Banked credits</span>
                <span className="font-mono text-ink">
                  {bankedCredits.units} / {bankedCredits.capUnits}
                </span>
              </div>
              <ProgressBar value={(bankedCredits.units / bankedCredits.capUnits) * 100} />
            </div>
          </Card>
        </div>
      </div>
    </>
  )
}
