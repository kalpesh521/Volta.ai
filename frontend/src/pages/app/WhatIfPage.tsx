import { useId, useMemo, useState } from 'react'
import { SampleBadge } from '@/components/app/Badge'
import { Card } from '@/components/app/Card'
import { Segmented, Slider } from '@/components/app/Choice'
import { PageHeader } from '@/components/app/PageHeader'
import { formatInr } from '@/lib/format'
import { simulateWhatIf } from '@/lib/whatIf'

type Tariff = 'flat' | 'tod' | 'slab'

const BASE_BILL = 1860
const TOD_FACTOR: Record<Tariff, number> = { flat: 1, tod: 0.9, slab: 1.04 }

export default function WhatIfPage() {
  const panelsId = useId()
  const batteryId = useId()
  const [addedKw, setAddedKw] = useState(2)
  const [addedBattery, setAddedBattery] = useState(5)
  const [tariff, setTariff] = useState<Tariff>('flat')
  const result = useMemo(
    () => simulateWhatIf({ addedKw, addedBatteryKwh: addedBattery }),
    [addedKw, addedBattery],
  )
  const newBill = Math.max(0, Math.round((BASE_BILL - result.yearlySavings / 12) * TOD_FACTOR[tariff]))
  const max = Math.max(BASE_BILL, newBill)

  return (
    <>
      <PageHeader
        title="What-if simulator"
        subtitle="See how upgrades change your bill and how fast they pay back."
        actions={<SampleBadge />}
      />
      <div className="grid gap-[14px] lg:grid-cols-[1fr_1.08fr]">
        <Card title="Configure">
          <div className="flex flex-col gap-6">
            <div>
              <label htmlFor={panelsId} className="text-[12px] text-ink-2">
                Add panels
              </label>
              <Slider
                id={panelsId}
                label="Add panels in kW"
                value={addedKw}
                min={0}
                max={5}
                step={0.5}
                onChange={setAddedKw}
                format={(v) => `+${v.toFixed(1)} kW`}
              />
            </div>
            <div>
              <label htmlFor={batteryId} className="text-[12px] text-ink-2">
                Add battery
              </label>
              <Slider
                id={batteryId}
                label="Add battery in kWh"
                value={addedBattery}
                min={0}
                max={15}
                step={1}
                onChange={setAddedBattery}
                format={(v) => `+${v} kWh`}
              />
            </div>
            <div className="flex flex-col gap-2">
              <span className="text-[12px] text-ink-2">Tariff type</span>
              <Segmented
                label="Tariff type"
                value={tariff}
                onChange={setTariff}
                options={[
                  { value: 'flat', label: 'Flat' },
                  { value: 'tod', label: 'Time-of-use' },
                  { value: 'slab', label: 'Slab' },
                ]}
              />
            </div>
          </div>
        </Card>
        <Card
          title="Projected outcome"
          action={<span className="text-[10px] text-mute">Illustrative estimate</span>}
        >
          <div className="grid gap-4 sm:grid-cols-3">
            {[
              ['New monthly bill', formatInr(newBill)],
              ['Yearly savings', formatInr(result.yearlySavings)],
              ['Payback', result.paybackYears === null ? '—' : `${result.paybackYears} yrs`],
            ].map(([label, value]) => (
              <div key={label}>
                <p className="text-[10px] tracking-[0.08em] text-mute uppercase">{label}</p>
                <p className="mt-1 font-mono text-[24px] text-ink tabular">{value}</p>
              </div>
            ))}
          </div>
          <div className="mt-6 flex flex-col gap-3">
            {[
              { label: 'Today', value: BASE_BILL, tone: 'bg-silver/50' },
              { label: 'After upgrade', value: newBill, tone: 'bg-sunrise' },
            ].map((bar) => (
              <div key={bar.label} className="flex items-center gap-3 text-[12px]">
                <span className="w-24 shrink-0 text-mute">{bar.label}</span>
                <div className="h-3 flex-1 rounded-full bg-surface-2">
                  <div
                    className={`h-full rounded-full ${bar.tone}`}
                    style={{ width: `${(bar.value / max) * 100}%` }}
                  />
                </div>
                <span className="w-16 text-right font-mono text-ink">{formatInr(bar.value)}</span>
              </div>
            ))}
          </div>
          <p className="mt-5 text-[11px] text-mute">
            Uses a 5 kW Pune home at ₹8.50/unit. Install cost {formatInr(result.installCost)}. Not a quote.
          </p>
        </Card>
      </div>
    </>
  )
}
