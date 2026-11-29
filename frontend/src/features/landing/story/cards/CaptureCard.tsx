import { Pill } from '@/components/ui/Pill'
import { storyCardsContent } from '@/content/landing'
import { CardShell, Footnote, Metric } from './CardShell'

export function CaptureCard() {
  const t = storyCardsContent.capture
  return (
    <CardShell
      title={t.title}
      aside={
        <Pill tone="success" live>
          {t.live}
        </Pill>
      }
    >
      <div className="grid grid-cols-3 gap-4">
        <Metric label={t.solar} value="4.82" unit="kW" tone="solar" />
        <Metric label={t.home} value="2.10" unit="kW" tone="load" />
        <Metric label={t.export} value="1.52" unit="kW" tone="grid" />
      </div>
      <Footnote>{t.footnote}</Footnote>
    </CardShell>
  )
}
