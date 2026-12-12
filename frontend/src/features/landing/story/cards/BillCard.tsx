import { CheckIcon, FileIcon } from '@/components/ui/icons'
import { storyCardsContent } from '@/content/landing'
import { cn } from '@/lib/cn'
import { CardShell } from './CardShell'

const LOW_CONFIDENCE = 80

export function BillCard() {
  const t = storyCardsContent.bill
  return (
    <CardShell>
      <div className="mb-4 flex items-center gap-3">
        <span className="grid size-9 place-items-center rounded-[10px] bg-surface-2 text-ink-2">
          <FileIcon size={18} />
        </span>
        <p className="flex-1 truncate font-mono text-[13px] text-ink">electricity-bill-nov.pdf</p>
        <span className="text-[12px] font-medium text-success-ink">{t.status}</span>
      </div>
      <dl className="space-y-1.5">
        {t.fields.map(({ label, amount, confidence }, i) => {
          const low = confidence < LOW_CONFIDENCE
          return (
            <div
              key={i}
              className={cn(
                'flex items-center justify-between gap-3 rounded-[10px] px-3 py-2 text-[13px]',
                low ? 'border border-volta/40 bg-volta/10' : 'bg-thumb',
              )}
            >
              <dt className="min-w-0 text-ink-2">{label}</dt>
              <dd className="shrink-0 font-mono text-[12px] text-ink tabular">
                {amount} ·{' '}
                <span className={low ? 'text-accent-ink' : 'text-mute'}>
                  {low ? `${confidence}% · ${t.confirm}` : `${confidence}%`}
                </span>
              </dd>
            </div>
          )
        })}
      </dl>
      <p className="mt-4 flex items-center gap-2 text-[12px] text-success-ink">
        <CheckIcon size={14} className="shrink-0" /> {t.matches}
      </p>
    </CardShell>
  )
}
