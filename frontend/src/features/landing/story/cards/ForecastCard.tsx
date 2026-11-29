import { storyCardsContent } from '@/content/landing'
import { CardShell, Metric } from './CardShell'

const CURVE = 'M0 70 C 40 70, 60 12, 110 10 S 180 70, 220 70'

export function ForecastCard() {
  const t = storyCardsContent.forecast
  return (
    <CardShell title={t.title} aside={<span className="font-mono text-[11px] text-mute">{t.place}</span>}>
      <svg viewBox="0 0 220 76" className="h-20 w-full" aria-hidden>
        <defs>
          <linearGradient id="forecast-fill" x1="0" x2="0" y1="0" y2="1">
            <stop offset="0" stopColor="#FFC72C" stopOpacity="0.45" />
            <stop offset="1" stopColor="#FFC72C" stopOpacity="0" />
          </linearGradient>
        </defs>
        <path d={`${CURVE} L220 76 L0 76 Z`} fill="url(#forecast-fill)" />
        <path d={CURVE} fill="none" stroke="#FF6A13" strokeWidth="1.5" strokeDasharray="4 3" />
      </svg>
      <div className="mt-3 grid grid-cols-2 gap-4">
        <Metric label={t.tomorrow} value="23.8" unit="kWh" tone="solar" />
        <Metric label={t.battery} value="78" unit="%" tone="volta" />
      </div>
    </CardShell>
  )
}
