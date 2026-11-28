import { useId, useMemo, useState } from 'react'
import { GlassCard } from '@/components/ui/GlassCard'
import { formatInr } from '@/lib/format'
import { simulateWhatIf } from '@/lib/whatIf'
import { Section, SectionHeading } from './SectionHeading'

const MAX_KW = 5

export function WhatIfTeaser() {
  const [addedKw, setAddedKw] = useState(2)
  const sliderId = useId()
  const result = useMemo(() => simulateWhatIf({ addedKw }), [addedKw])

  return (
    <Section className="grid items-center gap-12 lg:grid-cols-2 lg:gap-20">
      <SectionHeading
        eyebrow="What-if simulator"
        title="What if you add more panels?"
        body="Slide to see yearly savings and payback for a 5 kW home in Pune at ₹8.50 per unit. In the app, Volta uses your real tariff and history."
      />
      <GlassCard className="p-6 lg:p-8">
        <div className="flex items-baseline justify-between">
          <label htmlFor={sliderId} className="text-[14px] text-ink-2">
            Add panels
          </label>
          <output htmlFor={sliderId} className="font-mono text-[22px] text-ink tabular">
            +{addedKw.toFixed(1)} kW
          </output>
        </div>
        <input
          id={sliderId}
          type="range"
          min={0}
          max={MAX_KW}
          step={0.5}
          value={addedKw}
          onChange={(e) => setAddedKw(Number(e.target.value))}
          className="mt-4 h-11 w-full cursor-pointer accent-volta"
        />
        <div className="mt-6 grid grid-cols-2 gap-4 border-t border-line pt-6">
          <div>
            <p className="text-[11px] tracking-[0.04em] text-mute uppercase">Yearly savings</p>
            <p className="mt-1 font-mono text-[28px] text-ink tabular">{formatInr(result.yearlySavings)}</p>
          </div>
          <div>
            <p className="text-[11px] tracking-[0.04em] text-mute uppercase">Payback</p>
            <p className="mt-1 font-mono text-[28px] text-ink tabular">
              {result.paybackYears === null ? '—' : `${result.paybackYears} yrs`}
            </p>
          </div>
        </div>
        <p className="mt-4 text-[11px] text-mute">Illustrative estimate. Not a quote.</p>
      </GlassCard>
    </Section>
  )
}
