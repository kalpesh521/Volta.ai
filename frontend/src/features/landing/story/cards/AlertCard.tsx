import { useState } from 'react'
import { Toggle } from '@/components/ui/Toggle'
import { GlassCard } from '@/components/ui/GlassCard'
import { cn } from '@/lib/cn'

export function AlertCard() {
  const [automationOn, setAutomationOn] = useState(true)
  return (
    <div className="space-y-3">
      <GlassCard className="border-l-2 border-l-danger p-4">
        <div className="flex items-center justify-between text-[11px] text-mute">
          <span className="flex items-center gap-1.5">
            <span className="size-1.5 rounded-full bg-danger" /> Volta
          </span>
          <span className="font-mono">09:40</span>
        </div>
        <p className="mt-1.5 text-[14px] font-medium text-ink">Panel string B is 18% below expected.</p>
        <button type="button" className="mt-1 text-[12px] text-accent-ink hover:underline">
          Ask Suryaa why
        </button>
      </GlassCard>
      <GlassCard className={cn('p-4 transition-colors', !automationOn && 'border-danger/50')}>
        <div className="flex items-center justify-between gap-4">
          <div>
            <p className="text-[11px] text-mute">Kill switch</p>
            <p className="text-[14px] font-medium text-ink">
              {automationOn ? 'Automation on' : 'All automation stopped'}
            </p>
          </div>
          <Toggle checked={automationOn} onChange={setAutomationOn} label="Automation" size="lg" danger />
        </div>
        <p className="mt-2 text-[11px] text-mute">
          Critical appliances are never switched off. One tap stops everything.
        </p>
      </GlassCard>
    </div>
  )
}
