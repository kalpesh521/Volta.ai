import { LockIcon } from '@/components/ui/icons'
import { CardShell, Footnote } from './CardShell'

const ROWS = [
  { name: 'Geyser', time: '12:30', note: 'Save ~₹18 versus 7 pm' },
  { name: 'Washer', time: '10:00', note: 'Save ~₹6 versus 6 pm' },
  { name: 'EV charger', time: '11:00', note: 'Save ~₹42 versus peak' },
] as const

export function ScheduleCard() {
  return (
    <CardShell title="Best time to run">
      <ul className="space-y-2">
        {ROWS.map(({ name, time, note }) => (
          <li
            key={name}
            className="flex items-center justify-between gap-3 rounded-[12px] bg-thumb px-3 py-2.5"
          >
            <div>
              <p className="text-[13px] text-ink">{name}</p>
              <p className="text-[11px] text-mute">{note}</p>
            </div>
            <span className="font-mono text-[15px] text-accent-ink tabular">{time}</span>
          </li>
        ))}
        <li className="flex items-center justify-between gap-3 rounded-[12px] border border-volta/35 px-3 py-2.5">
          <div>
            <p className="text-[13px] text-ink">Fridge</p>
            <p className="text-[11px] text-mute">Locked. Never switched off.</p>
          </div>
          <span className="flex items-center gap-1 font-mono text-[11px] text-volta">
            <LockIcon size={13} /> critical
          </span>
        </li>
      </ul>
      <Footnote>Sample figures for a 5 kW home in Pune</Footnote>
    </CardShell>
  )
}
