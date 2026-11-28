import { useState } from 'react'
import { Toggle } from '@/components/ui/Toggle'
import { CardShell, Footnote } from './CardShell'

type ConsentKey = 'installer' | 'memory' | 'share'

const CONSENTS: readonly { key: ConsentKey; label: string; note: string }[] = [
  { key: 'installer', label: 'Installer access', note: 'System health only' },
  { key: 'memory', label: 'AI remembers my preferences', note: 'You can switch it off' },
  { key: 'share', label: 'Share summary card', note: 'Off by default' },
]

export function ReportCard() {
  const [consent, setConsent] = useState<Record<ConsentKey, boolean>>({
    installer: true,
    memory: true,
    share: false,
  })
  return (
    <CardShell
      title="Who sees what"
      aside={<span className="font-mono text-[11px] text-accent-ink">Best day: Tuesday, 24.6 kWh</span>}
    >
      <ul className="space-y-3">
        {CONSENTS.map(({ key, label, note }) => (
          <li key={key} className="flex items-center justify-between gap-4">
            <div>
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
      <Footnote>Download or delete all your data any time.</Footnote>
    </CardShell>
  )
}
