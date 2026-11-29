import { storyContent } from '@/content/landing'
import { cn } from '@/lib/cn'

type ChapterRailProps = { active: number; onSelect: (index: number) => void }

export function ChapterRail({ active, onSelect }: ChapterRailProps) {
  const t = storyContent
  return (
    <nav aria-label={t.chaptersLabel} className="pointer-events-auto">
      <ol className="flex flex-col items-end gap-1">
        {t.stops.map((stop, i) => {
          const current = i === active
          return (
            <li key={stop.id}>
              <button
                type="button"
                onClick={() => onSelect(i)}
                aria-current={current ? 'step' : undefined}
                aria-label={`${String(i + 1).padStart(2, '0')} ${stop.label}`}
                className="group flex h-6 items-center gap-3"
              >
                <span
                  className={cn(
                    'font-mono text-[11px] whitespace-nowrap transition-all duration-300 ease-out-expo',
                    current ? 'text-ink' : 'text-mute',
                    'translate-x-1 opacity-0 group-hover:translate-x-0 group-hover:opacity-100 group-focus-visible:translate-x-0 group-focus-visible:opacity-100',
                  )}
                >
                  {stop.label}
                </span>
                <span
                  className={cn(
                    'rounded-full transition-all duration-300 ease-out-expo',
                    current
                      ? 'h-4 w-1.5 bg-solar shadow-[0_0_12px_rgba(255,199,44,0.7)]'
                      : i < active
                        ? 'size-1.5 bg-volta/70'
                        : 'size-1.5 bg-line-strong group-hover:bg-ink-2',
                  )}
                />
              </button>
            </li>
          )
        })}
      </ol>
    </nav>
  )
}
