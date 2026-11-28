import { Button } from '@/components/ui/Button'
import { CheckIcon } from '@/components/ui/icons'
import { cn } from '@/lib/cn'
import { CardShell } from './CardShell'

const BLOCKS = [
  { key: 'When', text: 'battery > 80%', className: 'border-silver/50 bg-silver/10' },
  { key: 'If', text: 'sunny', className: 'border-solar/50 bg-solar/10' },
  { key: 'Then', text: 'geyser, 30 min', className: 'border-volta/50 bg-volta/10' },
  { key: 'Limits', text: 'once a day', className: 'border-steel/60 bg-transparent' },
] as const

export function RuleCard() {
  return (
    <CardShell>
      <p className="text-[13px] leading-snug text-ink-2 italic">
        “When the battery is above 80% and it’s sunny, run the geyser for 30 minutes.”
      </p>
      <ol className="relative mt-4 space-y-1.5 pl-4 before:absolute before:top-3 before:bottom-3 before:left-[5px] before:w-px before:bg-line-strong">
        {BLOCKS.map((block) => (
          <li
            key={block.key}
            className={cn(
              'relative flex items-center gap-2 rounded-[10px] border px-3 py-1.5 text-[12px]',
              block.className,
            )}
          >
            <span className="absolute top-1/2 -left-[14px] size-[7px] -translate-y-1/2 rounded-full bg-line-strong" />
            <span className="w-12 font-mono text-[10px] tracking-[0.04em] text-mute uppercase">
              {block.key}
            </span>
            <span className="text-ink">{block.text}</span>
          </li>
        ))}
      </ol>
      <div className="mt-3 flex gap-4 text-[12px] text-success">
        {['Safety check', 'Conflict check'].map((check) => (
          <span key={check} className="flex items-center gap-1">
            <CheckIcon size={13} /> {check}
          </span>
        ))}
      </div>
      <p className="mt-2 font-mono text-[11px] text-ink-2">Dry run, last 7 days: 5 runs · 6.2 kWh · ₹49</p>
      <div className="mt-4 flex items-center justify-between">
        <Button size="sm">Approve rule</Button>
        <span className="text-[11px] text-mute">Pause or delete any time</span>
      </div>
    </CardShell>
  )
}
