import { useState } from 'react'
import { Toggle } from '@/components/ui/Toggle'
import { storyCardsContent, type ConsentKey } from '@/content/landing'
import { CardShell, Footnote } from './CardShell'

export function ReportCard() {
  const [consent, setConsent] = useState<Record<ConsentKey, boolean>>({
    installer: true,
    memory: true,
    share: false,
  })
  const t = storyCardsContent.report
  return (
    <CardShell
      title={t.title}
      aside={<span className="font-mono text-[11px] text-accent-ink">{t.bestDay}</span>}
    >
      <ul className="space-y-3">
        {t.consents.map(({ key, label, note }) => (
          <li key={key} className="flex items-center justify-between gap-4">
            <div className="min-w-0">
              <p className="text-[13px] text-ink">{label}</p>
              <p className="text-[11px] text-mute">{note}</p>
            </div>
            <Toggle
              checked={consent[key]}
              label={label}
              onChange={(value) => setConsent((prev) => ({ ...prev, [key]: value }))}
            />
          </li>
        ))}
      </ul>
      <Footnote>{t.footnote}</Footnote>
    </CardShell>
  )
}
