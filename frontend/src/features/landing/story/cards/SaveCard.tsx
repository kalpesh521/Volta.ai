import { storyCardsContent } from '@/content/landing'
import { CardShell, Footnote } from './CardShell'

const CURVE = 'M0 50 C 30 46, 50 40, 80 42 S 130 30, 160 26 S 190 10, 200 4'

export function SaveCard() {
  const t = storyCardsContent.save
  return (
    <CardShell>
      <dl className="grid grid-cols-3 gap-3">
        {t.stats.map((stat, i) => (
          <div key={i} className="min-w-0">
            <dt className="sr-only">{stat.label}</dt>
            <dd
              className={`font-mono text-[20px] leading-none tabular ${stat.accent ? 'text-accent-ink' : 'text-ink'}`}
            >
              {stat.figure}
            </dd>
            <p className="mt-1 text-[10px] leading-tight text-mute">{stat.label}</p>
          </div>
        ))}
      </dl>
      <svg viewBox="0 0 200 56" className="mt-4 h-14 w-full" aria-hidden>
        <defs>
          <linearGradient id="save-fill" x1="0" x2="0" y1="0" y2="1">
            <stop offset="0" stopColor="#FFC72C" stopOpacity="0.4" />
            <stop offset="1" stopColor="#FFC72C" stopOpacity="0" />
          </linearGradient>
        </defs>
        <path d={`${CURVE} L200 56 L0 56 Z`} fill="url(#save-fill)" />
        <path d={CURVE} fill="none" stroke="#FFC72C" strokeWidth="1.5" />
      </svg>
      <Footnote>{t.footnote}</Footnote>
    </CardShell>
  )
}
