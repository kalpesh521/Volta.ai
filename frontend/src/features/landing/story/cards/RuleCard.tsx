import { Button } from '@/components/ui/Button'
import { CheckIcon } from '@/components/ui/icons'
import { storyCardsContent, type RuleBlockKey } from '@/content/landing'
import { cn } from '@/lib/cn'
import { CardShell } from './CardShell'

const BLOCK_STYLES: Record<RuleBlockKey, string> = {
  when: 'border-silver/50 bg-silver/10',
  if: 'border-solar/50 bg-solar/10',
  then: 'border-volta/50 bg-volta/10',
  limits: 'border-steel/60 bg-transparent',
}

export function RuleCard() {
  const t = storyCardsContent.rule
  return (
    <CardShell>
      <p className="text-[13px] leading-snug text-ink-2 italic">{t.quote}</p>
      <ol className="relative mt-4 space-y-1.5 pl-4 before:absolute before:top-3 before:bottom-3 before:left-[5px] before:w-px before:bg-line-strong">
        {t.blocks.map((block) => (
          <li
            key={block.key}
            className={cn(
              'relative flex items-center gap-2 rounded-[10px] border px-3 py-1.5 text-[12px]',
              BLOCK_STYLES[block.key],
            )}
          >
            <span className="absolute top-1/2 -left-[14px] size-[7px] -translate-y-1/2 rounded-full bg-line-strong" />
            <span className="min-w-12 shrink-0 font-mono text-[10px] tracking-[0.04em] text-mute uppercase">
              {block.label}
            </span>
            <span className="text-ink">{block.text}</span>
          </li>
        ))}
      </ol>
      <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-[12px] text-success-ink">
        {t.checks.map((check) => (
          <span key={check} className="flex items-center gap-1">
            <CheckIcon size={13} className="shrink-0" /> {check}
          </span>
        ))}
      </div>
      <p className="mt-2 font-mono text-[11px] text-ink-2">{t.dryRun}</p>
      <div className="mt-4 flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
        <Button size="sm">{t.approve}</Button>
        <span className="text-[11px] text-mute">{t.pauseNote}</span>
      </div>
    </CardShell>
  )
}
