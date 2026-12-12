import { ChatIcon } from '@/components/ui/icons'
import { storyCardsContent } from '@/content/landing'
import { CardShell } from './CardShell'

export function SuryaaCard() {
  const t = storyCardsContent.suryaa
  return (
    <div className="space-y-3">
      <div className="ml-auto w-fit rounded-[14px] rounded-br-[4px] bg-surface-2 px-3.5 py-2 text-[13px] text-ink">
        {t.question}
      </div>
      <CardShell>
        <p className="mb-1 flex items-center gap-2 text-[11px] text-mute">
          <ChatIcon size={14} className="text-volta-ink" /> Suryaa
        </p>
        <p className="font-display text-[19px] leading-tight font-medium text-ink">{t.headline}</p>
        <dl className="mt-3 space-y-1.5 text-[13px]">
          {t.rows.map((row, i) => (
            <div key={i} className="flex gap-3">
              <dt className="min-w-11 shrink-0 text-mute">{row.label}</dt>
              <dd className={row.accent ? 'font-mono text-accent-ink' : 'text-ink-2'}>{row.text}</dd>
            </div>
          ))}
        </dl>
        <div className="mt-4 flex flex-wrap gap-2">
          {t.sources.map((chip) => (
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
