import { CheckIcon } from '@/components/ui/icons'
import { storyCardsContent } from '@/content/landing'
import { cn } from '@/lib/cn'
import { CardShell } from './CardShell'

export function TwinCard() {
  const t = storyCardsContent.twin
  return (
    <CardShell title={t.title}>
      <div className="flex items-start gap-3 rounded-[14px] border border-success/30 bg-success/10 p-3">
        <span className="grid size-6 shrink-0 place-items-center rounded-full bg-success text-obsidian">
          <CheckIcon size={14} strokeWidth={2.2} />
        </span>
        <div>
          <p className="text-[13px] font-medium text-ink">{t.balanceTitle}</p>
          <p className="text-[12px] text-ink-2">{t.balanceBody}</p>
        </div>
      </div>
      <ul className="mt-3 divide-y divide-line">
        {t.sensors.map(({ name, status, ok }, i) => (
          <li key={i} className="flex items-center justify-between gap-3 py-2 text-[13px]">
            <span className="text-ink-2">{name}</span>
            <span
              className={cn(
                'flex shrink-0 items-center gap-1.5 font-mono text-[11px]',
                ok ? 'text-success-ink' : 'text-volta-ink',
              )}
            >
              <span className={cn('size-1.5 rounded-full', ok ? 'bg-success' : 'bg-volta')} />
              {status}
            </span>
          </li>
        ))}
      </ul>
    </CardShell>
  )
}
