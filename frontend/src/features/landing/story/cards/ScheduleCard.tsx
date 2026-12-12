import { LockIcon } from '@/components/ui/icons'
import { storyCardsContent } from '@/content/landing'
import { CardShell, Footnote } from './CardShell'

export function ScheduleCard() {
  const t = storyCardsContent.schedule
  return (
    <CardShell title={t.title}>
      <ul className="space-y-2">
        {t.rows.map(({ name, time, note }) => (
          <li
            key={time}
            className="flex items-center justify-between gap-3 rounded-[12px] bg-thumb px-3 py-2.5"
          >
            <div className="min-w-0">
              <p className="text-[13px] text-ink">{name}</p>
              <p className="text-[11px] text-mute">{note}</p>
            </div>
            <span className="font-mono text-[15px] text-accent-ink tabular">{time}</span>
          </li>
        ))}
        <li className="flex items-center justify-between gap-3 rounded-[12px] border border-volta/35 px-3 py-2.5">
          <div className="min-w-0">
            <p className="text-[13px] text-ink">{t.fridge}</p>
            <p className="text-[11px] text-mute">{t.fridgeNote}</p>
          </div>
          <span className="flex shrink-0 items-center gap-1 font-mono text-[11px] text-volta-ink">
            <LockIcon size={13} /> {t.critical}
          </span>
        </li>
      </ul>
      <Footnote>{t.footnote}</Footnote>
    </CardShell>
  )
}
