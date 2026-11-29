import { storyCardsContent } from '@/content/landing'
import { cn } from '@/lib/cn'
import { CardShell } from './CardShell'

export function ChannelsCard() {
  const t = storyCardsContent.channels
  return (
    <CardShell title={t.title}>
      <ul className="grid grid-cols-2 gap-2">
        {t.items.map(({ name, live }, i) => (
          <li
            key={i}
            className={cn(
              'flex items-center gap-2 rounded-[12px] px-3 py-3 text-[13px]',
              live ? 'bg-thumb text-ink' : 'border border-dashed border-line-strong text-mute',
            )}
          >
            <span className={cn('size-1.5 shrink-0 rounded-full', live ? 'bg-success' : 'bg-steel')} />
            {name}
          </li>
        ))}
      </ul>
    </CardShell>
  )
}
