import { useEffect, useId, useState } from 'react'
import { Link } from 'react-router'
import type { WhatIfIn } from '@/api/endpoints/billing'
import { errorMessage } from '@/api/errors'
import { Card } from '@/components/app/Card'
import { Slider } from '@/components/app/Choice'
import { Select } from '@/components/app/Field'
import { PageHeader } from '@/components/app/PageHeader'
import { ErrorState, Skeleton, Spinner } from '@/components/app/States'
import { Toggle } from '@/components/ui/Toggle'
import { useTariffPresets, useWhatIf } from '@/features/billing/queries'
import { formatInr } from '@/lib/format'
import { addsNothing, batteryVerdict, billBars, DEFAULT_WHAT_IF, paybackLabel } from '@/lib/whatIf'

/** The input settles for a moment before it is priced, so dragging a slider does not fire a request per step. */
function useSettled<T>(value: T, ms = 350): T {
  const [settled, setSettled] = useState(value)
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), ms)
    return () => clearTimeout(timer)
  }, [value, ms])
  return settled
}

function Figure({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div>
      <p className="text-[10px] tracking-[0.08em] text-mute uppercase">{label}</p>
      <p className="mt-1 font-mono text-[22px] text-ink tabular">{value}</p>
      {note && <p className="text-[11px] text-mute">{note}</p>}
    </div>
  )
}

export default function WhatIfPage() {
  const panelsId = useId()
  const batteryId = useId()
  const [input, setInput] = useState<WhatIfIn>(DEFAULT_WHAT_IF)
  const settled = useSettled(input)
  const { data: r, isPending, isError, error, refetch, isFetching } = useWhatIf(settled)
  const presets = useTariffPresets()
  const set = (patch: Partial<WhatIfIn>) => setInput((prev) => ({ ...prev, ...patch }))
  const nothing = addsNothing(settled)

  return (
    <>
      <PageHeader
        title="What-if simulator"
        subtitle="See how more panels or a battery would change your bill, priced on your own tariff and home."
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
                value={input.added_kwp}
                min={0}
                max={10}
                step={0.5}
                onChange={(v) => set({ added_kwp: v })}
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
                value={input.added_battery_kwh}
                min={0}
                max={20}
                step={1}
                onChange={(v) => set({ added_battery_kwh: v })}
                format={(v) => `+${v} kWh`}
              />
            </div>
            <div className="flex items-center justify-between gap-3">
              <div>
                <p className="text-[12px] text-ink-2">PM Surya Ghar subsidy</p>
                <p className="text-[11px] text-mute">First rooftop installation only; panels, not batteries.</p>
              </div>
              <Toggle
                checked={input.apply_subsidy}
                onChange={(v) => set({ apply_subsidy: v })}
                label="Apply PM Surya Ghar subsidy"
              />
            </div>
            <label className="flex flex-col gap-2 text-[12px] text-ink-2">
              Price on
              <Select
                value={input.tariff_preset ?? ''}
                onChange={(event) => set({ tariff_preset: event.target.value || null })}
              >
                <option value="">My tariff settings</option>
                {presets.data?.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.label} (illustrative)
                  </option>
                ))}
              </Select>
            </label>
            {r && (
              <p className="text-[11px] text-mute">
                Your home today: {r.existing_kwp.toFixed(1)} kW of panels
                {r.existing_battery_kwh > 0 ? `, ${r.existing_battery_kwh} kWh battery` : ', no battery'}, about{' '}
                {Math.round(r.monthly_load_kwh)} units a month.{' '}
                <Link to="/app/settings/tariff" className="text-accent-ink underline">
                  Tariff settings
                </Link>
              </p>
            )}
          </div>
        </Card>
        <Card
          title="Projected outcome"
          action={isFetching ? <Spinner /> : <span className="text-[10px] text-mute">Estimate, not a quote</span>}
        >
          {isPending ? (
            <Skeleton className="h-48 w-full" />
          ) : isError ? (
            <ErrorState message={errorMessage(error)} onRetry={() => void refetch()} />
          ) : (
            <div className="flex flex-col gap-6">
              <div className="grid gap-4 sm:grid-cols-3">
                <Figure
                  label="New monthly bill"
                  value={formatInr(r.new_monthly_bill_inr)}
                  note={`Never below ${formatInr(r.minimum_monthly_bill_inr)} (fixed charges and duty)`}
                />
                <Figure label="Yearly savings" value={formatInr(r.yearly_savings_inr)} note="Includes export income" />
                <Figure label="Payback" value={paybackLabel(r.payback_years, !nothing)} />
              </div>
              <div className="flex flex-col gap-3">
                {billBars(r).map((bar, i) => (
                  <div key={bar.label} className="flex items-center gap-3 text-[12px]">
                    <span className="w-24 shrink-0 text-mute">{bar.label}</span>
                    <div className="h-3 flex-1 rounded-full bg-surface-2">
                      <div
                        className={`h-full rounded-full ${i === 0 ? 'bg-silver/50' : 'bg-sunrise'}`}
                        style={{ width: `${bar.width}%` }}
                      />
                    </div>
                    <span className="w-16 text-right font-mono text-ink">{formatInr(bar.value)}</span>
                  </div>
                ))}
              </div>
              <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-[12px]">
                <dt className="text-mute">Export income a month</dt>
                <dd className="text-right font-mono text-ink">
                  {formatInr(r.current_export_income_month_inr)} → {formatInr(r.new_export_income_month_inr)}
                </dd>
                {settled.added_kwp > 0 && (
                  <>
                    <dt className="text-mute">Panels: saving a year / payback</dt>
                    <dd className="text-right font-mono text-ink">
                      {formatInr(r.panel_savings_year1_inr)} / {paybackLabel(r.panel_payback_years, true)}
                    </dd>
                    {r.marginal_self_use_percent !== null && (
                      <>
                        <dt className="text-mute">Extra solar you would use yourself</dt>
                        <dd className="text-right font-mono text-ink">{r.marginal_self_use_percent}%</dd>
                      </>
                    )}
                  </>
                )}
                {settled.added_battery_kwh > 0 && (
                  <>
                    <dt className="text-mute">Battery: saving a year / payback</dt>
                    <dd className="text-right font-mono text-ink">
                      {formatInr(r.battery_savings_year1_inr)} / {paybackLabel(r.battery_payback_years, true)}
                    </dd>
                  </>
                )}
                <dt className="text-mute">Upfront cost</dt>
                <dd className="text-right font-mono text-ink">
                  {formatInr(r.net_cost_inr)}
                  {r.subsidy_inr > 0 && <span className="text-success-ink"> (after {formatInr(r.subsidy_inr)} subsidy)</span>}
                </dd>
                <dt className="text-mute">25-year value today (NPV) / return</dt>
                <dd className="text-right font-mono text-ink">
                  {formatInr(r.npv_inr)} / {r.irr_percent === null ? '—' : `${r.irr_percent}%`}
                </dd>
              </dl>
              {[batteryVerdict(r, settled.added_battery_kwh), ...r.warnings].filter(Boolean).map((w) => (
                <p
                  key={w}
                  role="note"
                  className="rounded-[10px] border border-volta/35 bg-volta/12 px-3 py-2 text-[11px] leading-snug font-medium text-accent-ink"
                >
                  {w}
                </p>
              ))}
              <p className="text-[11px] text-mute">Priced on: {r.tariff_label}.</p>
            </div>
          )}
        </Card>
        {r && (
          <Card title="Assumptions" className="lg:col-span-2">
            <ul className="grid list-disc gap-1.5 pl-5 text-[12px] text-ink-2 md:grid-cols-2">
              {r.assumptions.map((a) => (
                <li key={a}>{a}</li>
              ))}
            </ul>
          </Card>
        )}
      </div>
    </>
  )
}
