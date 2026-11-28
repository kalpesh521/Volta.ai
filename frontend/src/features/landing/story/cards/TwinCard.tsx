import { CheckIcon } from '@/components/ui/icons'
import { cn } from '@/lib/cn'
import { CardShell } from './CardShell'

const SENSORS = [
  { name: 'Inverter', status: 'online' },
  { name: 'Grid meter', status: 'online' },
  { name: 'Battery', status: 'online' },
  { name: 'Weather sensor', status: 'stale · 25 min' },
] as const

export function TwinCard() {
  return (
    <CardShell title="Your digital twin">
      <div className="flex items-start gap-3 rounded-[14px] border border-success/30 bg-success/10 p-3">
        <span className="grid size-6 shrink-0 place-items-center rounded-full bg-success text-obsidian">
          <CheckIcon size={14} strokeWidth={2.2} />
        </span>
        <div>
          <p className="text-[13px] font-medium text-ink">Energy balance</p>
          <p className="text-[12px] text-ink-2">Sun + grid + battery = home load</p>
        </div>
      </div>
      <ul className="mt-3 divide-y divide-line">
        {SENSORS.map(({ name, status }) => (
          <li key={name} className="flex items-center justify-between py-2 text-[13px]">
            <span className="text-ink-2">{name}</span>
            <span
              className={cn(
                'flex items-center gap-1.5 font-mono text-[11px]',
                status === 'online' ? 'text-success' : 'text-volta',
              )}
            >
              <span
                className={cn('size-1.5 rounded-full', status === 'online' ? 'bg-success' : 'bg-volta')}
              />
              {status}
            </span>
          </li>
        ))}
      </ul>
    </CardShell>
  )
}
