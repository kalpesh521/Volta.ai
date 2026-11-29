import { storyCardsContent } from '@/content/landing'
import { CardShell, Footnote } from './CardShell'

const CURVE = 'M0 8 C 40 8, 70 12, 100 26 S 160 52, 200 54'

export function BatteryCard() {
  const t = storyCardsContent.battery
  return (
    <CardShell>
      <p className="text-[11px] tracking-[0.04em] text-mute uppercase">{t.title}</p>
      <p className="mt-1 font-display text-[32px] leading-none font-medium text-ink tabular">{t.duration}</p>
      <svg viewBox="0 0 200 64" className="mt-4 h-16 w-full" aria-hidden>
        <defs>
          <linearGradient id="backup-fill" x1="0" x2="0" y1="0" y2="1">
            <stop offset="0" stopColor="#FF6A13" stopOpacity="0.45" />
            <stop offset="1" stopColor="#FF6A13" stopOpacity="0" />
          </linearGradient>
        </defs>
        <path d={`${CURVE} L200 64 L0 64 Z`} fill="url(#backup-fill)" />
        <path d={CURVE} fill="none" stroke="#FF6A13" strokeWidth="1.5" />
        <line x1="0" x2="200" y1="54" y2="54" stroke="#C7CBD1" strokeDasharray="3 3" strokeWidth="1" />
      </svg>
      <Footnote>{t.footnote}</Footnote>
    </CardShell>
  )
}
