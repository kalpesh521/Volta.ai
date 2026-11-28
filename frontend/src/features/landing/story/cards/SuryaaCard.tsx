import { ChatIcon } from '@/components/ui/icons'
import { CardShell } from './CardShell'

const ROWS = [
  { label: 'Why', text: 'The geyser ran in your peak slot.' },
  { label: 'Do', text: 'Run it at 12:30 instead.' },
  { label: 'Worth', text: '~₹18 a day', accent: true },
] as const

export function SuryaaCard() {
  return (
    <div className="space-y-3">
      <div className="ml-auto w-fit rounded-[14px] rounded-br-[4px] bg-surface-2 px-3.5 py-2 text-[13px] text-ink">
        Why was my bill higher?
      </div>
      <CardShell>
        <p className="mb-1 flex items-center gap-2 text-[11px] text-mute">
          <ChatIcon size={14} className="text-volta" /> Suryaa
        </p>
        <p className="font-display text-[19px] leading-tight font-medium text-ink">
          Imports after 7 pm rose 41%.
        </p>
        <dl className="mt-3 space-y-1.5 text-[13px]">
          {ROWS.map((row) => (
            <div key={row.label} className="flex gap-3">
              <dt className="w-11 shrink-0 text-mute">{row.label}</dt>
              <dd className={'accent' in row ? 'font-mono text-accent-ink' : 'text-ink-2'}>{row.text}</dd>
            </div>
          ))}
        </dl>
        <div className="mt-4 flex flex-wrap gap-2">
          {['Bill · Nov · p.1', 'Data 14:32 · high'].map((chip) => (
            <span
              key={chip}
              className="rounded-full border border-line px-2.5 py-1 font-mono text-[10px] text-ink-2"
            >
              {chip}
            </span>
          ))}
        </div>
      </CardShell>
    </div>
  )
}
