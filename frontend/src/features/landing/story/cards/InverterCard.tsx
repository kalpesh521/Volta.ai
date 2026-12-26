import { Pill } from '@/components/ui/Pill'
import { storyCardsContent, type ReadingQuality } from '@/content/landing'
import { cn } from '@/lib/cn'
import { CardShell, Footnote } from './CardShell'

const QUALITY_TONE: Record<ReadingQuality, string> = {
  measured: 'text-success-ink',
  estimated: 'text-accent-ink',
  missing: 'text-mute',
}

export function InverterCard() {
  const t = storyCardsContent.inverter
  return (
    <CardShell
      title={t.title}
      aside={
        <Pill tone="success" live>
          {t.status}
        </Pill>
      }
    >
      <ul className="flex flex-wrap gap-1.5">
        {t.brands.map((brand) => (
          <li key={brand} className="rounded-full bg-thumb px-2.5 py-1 font-mono text-[11px] text-ink">
            {brand}
          </li>
        ))}
        <li className="rounded-full border border-dashed border-line-strong px-2.5 py-1 font-mono text-[11px] text-ink-2">
          {t.webhook}
        </li>
      </ul>
      <dl className="mt-4 divide-y divide-line">
        {t.readings.map(({ label, value, quality, note }) => (
          <div key={label} className="flex items-baseline justify-between gap-3 py-2 text-[13px]">
            <dt className="text-ink-2">{label}</dt>
            <dd className="flex items-baseline gap-2">
              <span className={cn('font-mono text-ink tabular', quality === 'missing' && 'text-mute')}>
                {value}
              </span>
              <span
                className={cn(
                  'font-mono text-[10px]',
                  QUALITY_TONE[quality],
                  quality === 'estimated' && 'rounded-full border border-solar/40 px-1.5 py-px',
                )}
              >
                {note}
              </span>
            </dd>
          </div>
        ))}
      </dl>
      <Footnote>{t.footnote}</Footnote>
    </CardShell>
  )
}
